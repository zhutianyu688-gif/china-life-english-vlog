// Native Apple Silicon AI Natural Face Beauty Filter
// Uses Apple Vision (Neural Engine face landmarks) + CoreImage (Metal GPU) + AVFoundation (VideoToolbox H.264)
// Build: clang -fobjc-arc -O3 face_beauty.m -o face_beauty -framework Foundation -framework AVFoundation -framework CoreImage -framework CoreGraphics -framework CoreVideo -framework Vision -framework CoreMedia
// Usage: face_beauty <input.mp4> <output.mp4> [--smooth 0.45] [--brighten 0.12] [--bitrate 10000000] [--split]

#import <Foundation/Foundation.h>
#import <AVFoundation/AVFoundation.h>
#import <CoreImage/CoreImage.h>
#import <CoreGraphics/CoreGraphics.h>
#import <CoreVideo/CoreVideo.h>
#import <CoreMedia/CoreMedia.h>
#import <Vision/Vision.h>

typedef struct {
    const char *inputPath;
    const char *outputPath;
    float smooth;
    float brighten;
    int bitrate;
    int detectInterval;
    BOOL splitCompare;
} Config;

static void getRegionPoints(VNFaceLandmarkRegion2D *region, CGRect bbox, CGFloat imgW, CGFloat imgH,
                            CGPoint **outPts, NSUInteger *outCount) {
    *outPts = NULL;
    *outCount = 0;
    if (!region || region.pointCount == 0) return;
    NSUInteger n = region.pointCount;
    const CGPoint *norm = region.normalizedPoints;
    CGPoint *pts = (CGPoint *)malloc(sizeof(CGPoint) * n);
    for (NSUInteger i = 0; i < n; i++) {
        pts[i].x = (bbox.origin.x + norm[i].x * bbox.size.width) * imgW;
        pts[i].y = (bbox.origin.y + norm[i].y * bbox.size.height) * imgH;
    }
    *outPts = pts;
    *outCount = n;
}

static void expandPolygon(CGPoint *pts, NSUInteger n, CGFloat scale) {
    if (!pts || n == 0) return;
    CGFloat cx = 0, cy = 0;
    for (NSUInteger i = 0; i < n; i++) { cx += pts[i].x; cy += pts[i].y; }
    cx /= (CGFloat)n;
    cy /= (CGFloat)n;
    for (NSUInteger i = 0; i < n; i++) {
        pts[i].x = cx + (pts[i].x - cx) * scale;
        pts[i].y = cy + (pts[i].y - cy) * scale;
    }
}

static void fillPoly(CGContextRef ctx, const CGPoint *pts, NSUInteger n) {
    if (!pts || n < 3) return;
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, pts[0].x, pts[0].y);
    for (NSUInteger i = 1; i < n; i++) {
        CGContextAddLineToPoint(ctx, pts[i].x, pts[i].y);
    }
    CGContextClosePath(ctx);
    CGContextFillPath(ctx);
}

static void strokePolyline(CGContextRef ctx, const CGPoint *pts, NSUInteger n, CGFloat lineWidth) {
    if (!pts || n < 2) return;
    CGContextSetLineWidth(ctx, lineWidth);
    CGContextSetLineCap(ctx, kCGLineCapRound);
    CGContextSetLineJoin(ctx, kCGLineJoinRound);
    CGContextBeginPath(ctx);
    CGContextMoveToPoint(ctx, pts[0].x, pts[0].y);
    for (NSUInteger i = 1; i < n; i++) {
        CGContextAddLineToPoint(ctx, pts[i].x, pts[i].y);
    }
    CGContextStrokePath(ctx);
}

static CIImage *buildFaceMask(NSArray<VNFaceObservation *> *observations, int width, int height) {
    if (observations.count == 0) return nil;

    int mw = MAX(64, width / 2);
    int mh = MAX(64, height / 2);
    CGFloat fW = (CGFloat)mw;
    CGFloat fH = (CGFloat)mh;

    CGColorSpaceRef grayCS = CGColorSpaceCreateDeviceGray();
    CGContextRef ctx = CGBitmapContextCreate(NULL, (size_t)mw, (size_t)mh, 8, (size_t)mw, grayCS, (CGBitmapInfo)kCGImageAlphaNone);
    CGColorSpaceRelease(grayCS);
    if (!ctx) return nil;

    CGContextSetGrayFillColor(ctx, 0.0, 1.0);
    CGContextFillRect(ctx, CGRectMake(0, 0, fW, fH));
    CGContextSetAllowsAntialiasing(ctx, true);
    CGContextSetShouldAntialias(ctx, true);

    CGFloat maxFaceW = 0;

    for (VNFaceObservation *obs in observations) {
        CGRect bbox = obs.boundingBox;
        CGFloat faceW = bbox.size.width * fW;
        CGFloat faceH = bbox.size.height * fH;
        if (faceW < 18.0) continue;
        if (faceW > maxFaceW) maxFaceW = faceW;

        CGContextSetGrayFillColor(ctx, 1.0, 1.0);
        VNFaceLandmarks2D *lm = obs.landmarks;
        if (lm && lm.faceContour && lm.faceContour.pointCount >= 5) {
            CGPoint *contour = NULL; NSUInteger cn = 0;
            getRegionPoints(lm.faceContour, bbox, fW, fH, &contour, &cn);

            CGPoint *lb = NULL; NSUInteger lbn = 0;
            CGPoint *rb = NULL; NSUInteger rbn = 0;
            getRegionPoints(lm.leftEyebrow, bbox, fW, fH, &lb, &lbn);
            getRegionPoints(lm.rightEyebrow, bbox, fW, fH, &rb, &rbn);

            CGFloat browMaxY = CGRectGetMaxY(bbox) * fH;
            BOOL foundBrow = NO;
            CGFloat maxBY = 0;
            for (NSUInteger i = 0; i < lbn; i++) { if (!foundBrow || lb[i].y > maxBY) { maxBY = lb[i].y; foundBrow = YES; } }
            for (NSUInteger i = 0; i < rbn; i++) { if (!foundBrow || rb[i].y > maxBY) { maxBY = rb[i].y; foundBrow = YES; } }
            if (foundBrow) browMaxY = maxBY;

            CGFloat chinMinY = contour[0].y;
            for (NSUInteger i = 1; i < cn; i++) { if (contour[i].y < chinMinY) chinMinY = contour[i].y; }

            CGFloat foreheadH = MAX(faceH * 0.28, (browMaxY - chinMinY) * 0.36);
            CGFloat topY = MIN(fH - 1.0, browMaxY + foreheadH);
            CGPoint firstPt = contour[0];
            CGPoint lastPt = contour[cn - 1];
            CGFloat midTopX = (firstPt.x + lastPt.x) * 0.5;

            NSUInteger fullN = cn + 3;
            CGPoint *fullFace = (CGPoint *)malloc(sizeof(CGPoint) * fullN);
            memcpy(fullFace, contour, sizeof(CGPoint) * cn);
            fullFace[cn + 0] = CGPointMake(lastPt.x * 0.85 + midTopX * 0.15, lastPt.y * 0.35 + topY * 0.65);
            fullFace[cn + 1] = CGPointMake(midTopX, topY);
            fullFace[cn + 2] = CGPointMake(firstPt.x * 0.85 + midTopX * 0.15, firstPt.y * 0.35 + topY * 0.65);

            expandPolygon(fullFace, fullN, 0.97);
            fillPoly(ctx, fullFace, fullN);

            free(fullFace);
            free(contour);

            // Cut out eyes, eyebrows, nostrils/lips so facial features stay 100% sharp!
            CGContextSetGrayFillColor(ctx, 0.0, 1.0);
            CGContextSetGrayStrokeColor(ctx, 0.0, 1.0);

            CGPoint *le = NULL; NSUInteger len = 0;
            CGPoint *re = NULL; NSUInteger ren = 0;
            CGPoint *lips = NULL; NSUInteger lipsn = 0;
            getRegionPoints(lm.leftEye, bbox, fW, fH, &le, &len);
            getRegionPoints(lm.rightEye, bbox, fW, fH, &re, &ren);
            getRegionPoints(lm.outerLips, bbox, fW, fH, &lips, &lipsn);

            expandPolygon(le, len, 1.48);
            expandPolygon(re, ren, 1.48);
            expandPolygon(lips, lipsn, 1.18);
            fillPoly(ctx, le, len);
            fillPoly(ctx, re, ren);
            fillPoly(ctx, lips, lipsn);

            CGFloat browW = MAX(3.0, faceH * 0.068);
            strokePolyline(ctx, lb, lbn, browW);
            strokePolyline(ctx, rb, rbn, browW);

            free(le); free(re); free(lips); free(lb); free(rb);
        } else {
            CGRect r = CGRectMake(bbox.origin.x * fW, bbox.origin.y * fH, faceW, faceH);
            CGContextFillEllipseInRect(ctx, CGRectInset(r, faceW * 0.08, faceH * 0.06));
        }
    }

    if (maxFaceW <= 0) {
        CGContextRelease(ctx);
        return nil;
    }

    CGImageRef cgMask = CGBitmapContextCreateImage(ctx);
    CGContextRelease(ctx);
    if (!cgMask) return nil;

    CIImage *ciMask = [CIImage imageWithCGImage:cgMask];
    CGImageRelease(cgMask);

    double feather = MAX(4.0, MIN(22.0, (double)maxFaceW * 0.045));
    ciMask = [[[ciMask imageByClampingToExtent]
               imageByApplyingFilter:@"CIGaussianBlur" withInputParameters:@{kCIInputRadiusKey: @(feather)}]
              imageByCroppingToRect:CGRectMake(0, 0, fW, fH)];

    CGFloat sx = (CGFloat)width / fW;
    CGFloat sy = (CGFloat)height / fH;
    return [[ciMask imageByApplyingTransform:CGAffineTransformMakeScale(sx, sy)]
            imageByCroppingToRect:CGRectMake(0, 0, width, height)];
}

static CIImage *applyBeauty(CIImage *input, CIImage *mask, float smooth, float brighten) {
    CGRect extent = input.extent;

    // 1. Hair/dark-feature luminance gate (keeps dark bangs overlapping forehead 100% sharp!)
    CIImage *luma = [input imageByApplyingFilter:@"CIColorMatrix" withInputParameters:@{
        @"inputRVector": [CIVector vectorWithX:0.299 Y:0.587 Z:0.114 W:0],
        @"inputGVector": [CIVector vectorWithX:0.299 Y:0.587 Z:0.114 W:0],
        @"inputBVector": [CIVector vectorWithX:0.299 Y:0.587 Z:0.114 W:0],
        @"inputAVector": [CIVector vectorWithX:0 Y:0 Z:0 W:1],
        @"inputBiasVector": [CIVector vectorWithX:0 Y:0 Z:0 W:0]
    }];
    luma = [luma imageByApplyingFilter:@"CIColorClamp" withInputParameters:@{
        @"inputMinComponents": [CIVector vectorWithX:0.16 Y:0.16 Z:0.16 W:0],
        @"inputMaxComponents": [CIVector vectorWithX:0.34 Y:0.34 Z:0.34 W:1]
    }];
    luma = [luma imageByApplyingFilter:@"CIColorMatrix" withInputParameters:@{
        @"inputRVector": [CIVector vectorWithX:5.55 Y:0 Z:0 W:0],
        @"inputGVector": [CIVector vectorWithX:0 Y:5.55 Z:0 W:0],
        @"inputBVector": [CIVector vectorWithX:0 Y:0 Z:5.55 W:0],
        @"inputAVector": [CIVector vectorWithX:0 Y:0 Z:0 W:1],
        @"inputBiasVector": [CIVector vectorWithX:-0.89 Y:-0.89 Z:-0.89 W:0]
    }];
    luma = [[[luma imageByClampingToExtent]
             imageByApplyingFilter:@"CIGaussianBlur" withInputParameters:@{kCIInputRadiusKey: @(3.0)}]
            imageByCroppingToRect:extent];

    CIImage *effectiveMask = [[mask imageByApplyingFilter:@"CIMultiplyCompositing" withInputParameters:@{
        kCIInputBackgroundImageKey: luma
    }] imageByCroppingToRect:extent];

    // 2. Pro dual-scale edge-preserving skin smoothing (visibly clears pores, acne marks & uneven texture while keeping edges crisp)
    CIImage *denoised = [[[input imageByClampingToExtent]
                          imageByApplyingFilter:@"CINoiseReduction" withInputParameters:@{
                              @"inputNoiseLevel": @(0.03 + smooth * 0.075),
                              @"inputSharpness": @(0.25)
                          }] imageByCroppingToRect:extent];

    // Medium-radius surface smoothing to soften pores & fine shadows
    double midRadius = MAX(2.0, (4.0 + smooth * 9.5) * (extent.size.width / 1920.0));
    CIImage *midSoft = [[[denoised imageByClampingToExtent]
                         imageByApplyingFilter:@"CIGaussianBlur" withInputParameters:@{kCIInputRadiusKey: @(midRadius)}]
                        imageByCroppingToRect:extent];

    // Broad low-frequency pass to gently even out blotchy redness/under-eye shadows
    double broadRadius = MAX(5.0, (10.0 + smooth * 14.0) * (extent.size.width / 1920.0));
    CIImage *broadSoft = [[[denoised imageByClampingToExtent]
                           imageByApplyingFilter:@"CIGaussianBlur" withInputParameters:@{kCIInputRadiusKey: @(broadRadius)}]
                          imageByCroppingToRect:extent];

    CGFloat midAlpha = (CGFloat)MIN(0.78, smooth * 0.96);
    CIImage *midMix = [[CIImage imageWithColor:[CIColor colorWithRed:midAlpha green:midAlpha blue:midAlpha alpha:1.0]]
                       imageByCroppingToRect:extent];
    CIImage *retouched = [[midSoft imageByApplyingFilter:@"CIBlendWithMask" withInputParameters:@{
        kCIInputBackgroundImageKey: denoised,
        kCIInputMaskImageKey: midMix
    }] imageByCroppingToRect:extent];

    CGFloat broadAlpha = (CGFloat)MIN(0.32, smooth * 0.36);
    CIImage *broadMix = [[CIImage imageWithColor:[CIColor colorWithRed:broadAlpha green:broadAlpha blue:broadAlpha alpha:1.0]]
                         imageByCroppingToRect:extent];
    retouched = [[broadSoft imageByApplyingFilter:@"CIBlendWithMask" withInputParameters:@{
        kCIInputBackgroundImageKey: retouched,
        kCIInputMaskImageKey: broadMix
    }] imageByCroppingToRect:extent];

    // Subtle micro-texture retention so skin still looks real, not foggy
    retouched = [retouched imageByApplyingFilter:@"CISharpenLuminance" withInputParameters:@{
        kCIInputSharpnessKey: @(0.12)
    }];

    // 3. Clean luminous complexion lift (brighten dull cast & under-eye shadows, reduce redness/oiliness)
    if (brighten > 0.001f) {
        retouched = [retouched imageByApplyingFilter:@"CIExposureAdjust" withInputParameters:@{
            kCIInputEVKey: @(brighten * 1.15)
        }];
        retouched = [retouched imageByApplyingFilter:@"CIHighlightShadowAdjust" withInputParameters:@{
            @"inputShadowAmount": @(MIN(0.65, brighten * 1.15)),
            @"inputHighlightAmount": @(1.0 - brighten * 0.20)
        }];
        retouched = [retouched imageByApplyingFilter:@"CIColorControls" withInputParameters:@{
            kCIInputSaturationKey: @(1.0 - brighten * 0.16),
            kCIInputContrastKey: @(1.0 + brighten * 0.05)
        }];
    }

    // 4. Composite ONLY inside feathered face skin mask
    return [[retouched imageByApplyingFilter:@"CIBlendWithMask" withInputParameters:@{
        kCIInputBackgroundImageKey: input,
        kCIInputMaskImageKey: effectiveMask
    }] imageByCroppingToRect:extent];
}

static CIImage *makeSplitCompare(CIImage *original, CIImage *processed) {
    CGRect ext = original.extent;
    CGFloat midX = CGRectGetMidX(ext);
    CIImage *leftHalf = [original imageByCroppingToRect:CGRectMake(ext.origin.x, ext.origin.y, midX - ext.origin.x, ext.size.height)];
    CIImage *rightHalf = [processed imageByCroppingToRect:CGRectMake(midX, ext.origin.y, CGRectGetMaxX(ext) - midX, ext.size.height)];
    CIImage *divider = [[CIImage imageWithColor:[CIColor colorWithRed:1.0 green:0.84 blue:0.2 alpha:0.95]]
                        imageByCroppingToRect:CGRectMake(midX - 2.0, ext.origin.y, 4.0, ext.size.height)];
    return [[divider imageByCompositingOverImage:[leftHalf imageByCompositingOverImage:rightHalf]]
            imageByCroppingToRect:ext];
}

int main(int argc, const char * argv[]) {
    @autoreleasepool {
        Config cfg = {NULL, NULL, 0.82f, 0.25f, 10000000, 2, NO};
        NSMutableArray<NSString *> *pos = [NSMutableArray array];
        for (int i = 1; i < argc; i++) {
            NSString *a = [NSString stringWithUTF8String:argv[i]];
            if ([a isEqualToString:@"--smooth"] && i + 1 < argc) {
                cfg.smooth = MAX(0.0f, MIN(1.0f, strtof(argv[++i], NULL)));
            } else if ([a isEqualToString:@"--brighten"] && i + 1 < argc) {
                cfg.brighten = MAX(0.0f, MIN(0.5f, strtof(argv[++i], NULL)));
            } else if ([a isEqualToString:@"--bitrate"] && i + 1 < argc) {
                cfg.bitrate = atoi(argv[++i]);
            } else if ([a isEqualToString:@"--detect-interval"] && i + 1 < argc) {
                cfg.detectInterval = MAX(1, atoi(argv[++i]));
            } else if ([a isEqualToString:@"--split"]) {
                cfg.splitCompare = YES;
            } else {
                [pos addObject:a];
            }
        }
        if (pos.count < 2) {
            fprintf(stderr, "Usage: face_beauty <input.mp4> <output.mp4> [--smooth 0.45] [--brighten 0.12] [--bitrate 10000000] [--detect-interval 2] [--split]\n");
            return 1;
        }
        cfg.inputPath = pos[0].UTF8String;
        cfg.outputPath = pos[1].UTF8String;

        NSURL *inURL = [NSURL fileURLWithPath:pos[0]];
        NSURL *outURL = [NSURL fileURLWithPath:pos[1]];
        if ([[NSFileManager defaultManager] fileExistsAtPath:outURL.path]) {
            fprintf(stderr, "Choose a new output file.\n");
            return 1;
        }

        AVAsset *asset = [AVAsset assetWithURL:inURL];
        NSArray<AVAssetTrack *> *vTracks = [asset tracksWithMediaType:AVMediaTypeVideo];
        if (vTracks.count == 0) {
            fprintf(stderr, "Error: no video track\n");
            return 1;
        }
        AVAssetTrack *vTrack = vTracks[0];
        AVAssetTrack *aTrack = [asset tracksWithMediaType:AVMediaTypeAudio].firstObject;

        CGAffineTransform transform = vTrack.preferredTransform;
        CGSize tSize = CGSizeApplyAffineTransform(vTrack.naturalSize, transform);
        int width = (int)llround(fabs(tSize.width));
        int height = (int)llround(fabs(tSize.height));

        NSError *err = nil;
        AVAssetReader *reader = [[AVAssetReader alloc] initWithAsset:asset error:&err];
        if (!reader) { fprintf(stderr, "Reader error: %s\n", err.localizedDescription.UTF8String); return 1; }

        AVAssetReaderTrackOutput *vOut = [[AVAssetReaderTrackOutput alloc] initWithTrack:vTrack outputSettings:@{
            (id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA)
        }];
        vOut.alwaysCopiesSampleData = NO;
        [reader addOutput:vOut];

        AVAssetReaderTrackOutput *aOut = nil;
        if (aTrack) {
            aOut = [[AVAssetReaderTrackOutput alloc] initWithTrack:aTrack outputSettings:nil];
            aOut.alwaysCopiesSampleData = NO;
            [reader addOutput:aOut];
        }

        AVAssetWriter *writer = [[AVAssetWriter alloc] initWithURL:outURL fileType:AVFileTypeMPEG4 error:&err];
        if (!writer) { fprintf(stderr, "Writer error: %s\n", err.localizedDescription.UTF8String); return 1; }

        NSDictionary *vSettings = @{
            AVVideoCodecKey: AVVideoCodecTypeH264,
            AVVideoWidthKey: @(width),
            AVVideoHeightKey: @(height),
            AVVideoCompressionPropertiesKey: @{
                AVVideoAverageBitRateKey: @(cfg.bitrate),
                AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel
            }
        };
        AVAssetWriterInput *vIn = [[AVAssetWriterInput alloc] initWithMediaType:AVMediaTypeVideo outputSettings:vSettings];
        vIn.expectsMediaDataInRealTime = NO;
        AVAssetWriterInputPixelBufferAdaptor *adaptor = [[AVAssetWriterInputPixelBufferAdaptor alloc]
            initWithAssetWriterInput:vIn sourcePixelBufferAttributes:@{
                (id)kCVPixelBufferPixelFormatTypeKey: @(kCVPixelFormatType_32BGRA),
                (id)kCVPixelBufferWidthKey: @(width),
                (id)kCVPixelBufferHeightKey: @(height)
            }];
        [writer addInput:vIn];

        AVAssetWriterInput *aIn = nil;
        if (aTrack) {
            CMFormatDescriptionRef fmt = (__bridge CMFormatDescriptionRef)aTrack.formatDescriptions.firstObject;
            aIn = [[AVAssetWriterInput alloc] initWithMediaType:AVMediaTypeAudio outputSettings:nil sourceFormatHint:fmt];
            aIn.expectsMediaDataInRealTime = NO;
            [writer addInput:aIn];
        }

        CIContext *ciContext = [CIContext contextWithOptions:@{kCIContextUseSoftwareRenderer: @NO}];
        CGColorSpaceRef rgbCS = CGColorSpaceCreateDeviceRGB();
        NSDate *start = [NSDate date];

        if (![reader startReading] || ![writer startWriting]) {
            fprintf(stderr, "Failed to start reader/writer\n");
            return 1;
        }
        [writer startSessionAtSourceTime:kCMTimeZero];

        dispatch_group_t grp = dispatch_group_create();

        if (aOut && aIn) {
            dispatch_group_enter(grp);
            dispatch_queue_t aq = dispatch_queue_create("audio.copy", DISPATCH_QUEUE_SERIAL);
            [aIn requestMediaDataWhenReadyOnQueue:aq usingBlock:^{
                while (aIn.isReadyForMoreMediaData) {
                    CMSampleBufferRef sb = [aOut copyNextSampleBuffer];
                    if (sb) {
                        [aIn appendSampleBuffer:sb];
                        CFRelease(sb);
                    } else {
                        [aIn markAsFinished];
                        dispatch_group_leave(grp);
                        break;
                    }
                }
            }];
        }

        dispatch_group_enter(grp);
        dispatch_queue_t vq = dispatch_queue_create("video.process", DISPATCH_QUEUE_SERIAL);
        __block int frameIdx = 0;
        __block int detectedCount = 0;
        __block CIImage *lastMask = nil;

        [vIn requestMediaDataWhenReadyOnQueue:vq usingBlock:^{
            while (vIn.isReadyForMoreMediaData) {
                @autoreleasepool {
                    CMSampleBufferRef sb = [vOut copyNextSampleBuffer];
                    if (!sb) {
                        [vIn markAsFinished];
                        dispatch_group_leave(grp);
                        return;
                    }
                    CMTime pts = CMSampleBufferGetPresentationTimeStamp(sb);
                    CVImageBufferRef pb = CMSampleBufferGetImageBuffer(sb);
                    if (!pb) { CFRelease(sb); continue; }

                    CIImage *ciImg = [CIImage imageWithCVPixelBuffer:pb];
                    if (!CGAffineTransformIsIdentity(transform)) {
                        ciImg = [ciImg imageByApplyingTransform:transform];
                        CGRect e = ciImg.extent;
                        ciImg = [ciImg imageByApplyingTransform:CGAffineTransformMakeTranslation(-e.origin.x, -e.origin.y)];
                    }

                    if (frameIdx % cfg.detectInterval == 0) {
                        VNDetectFaceLandmarksRequest *req = [[VNDetectFaceLandmarksRequest alloc] init];
                        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCIImage:ciImg options:@{}];
                        if ([handler performRequests:@[req] error:nil] && req.results.count > 0) {
                            lastMask = buildFaceMask(req.results, width, height);
                            detectedCount++;
                        } else {
                            lastMask = nil;
                        }
                    }

                    CIImage *outCI = ciImg;
                    if (lastMask && (cfg.smooth > 0.001f || cfg.brighten > 0.001f)) {
                        CIImage *beautified = applyBeauty(ciImg, lastMask, cfg.smooth, cfg.brighten);
                        outCI = cfg.splitCompare ? makeSplitCompare(ciImg, beautified) : beautified;
                    }

                    CVPixelBufferRef destPB = NULL;
                    if (adaptor.pixelBufferPool) {
                        CVPixelBufferPoolCreatePixelBuffer(kCFAllocatorDefault, adaptor.pixelBufferPool, &destPB);
                    }
                    if (destPB) {
                        [ciContext render:outCI toCVPixelBuffer:destPB bounds:CGRectMake(0, 0, width, height) colorSpace:rgbCS];
                        [adaptor appendPixelBuffer:destPB withPresentationTime:pts];
                        CVPixelBufferRelease(destPB);
                    }
                    CFRelease(sb);
                    frameIdx++;
                }
            }
        }];

        dispatch_group_wait(grp, DISPATCH_TIME_FOREVER);
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        [writer finishWritingWithCompletionHandler:^{ dispatch_semaphore_signal(sem); }];
        dispatch_semaphore_wait(sem, DISPATCH_TIME_FOREVER);
        CGColorSpaceRelease(rgbCS);

        if (writer.status != AVAssetWriterStatusCompleted) {
            fprintf(stderr, "Writer failed: %s\n", writer.error.localizedDescription.UTF8String);
            return 1;
        }
        double elapsed = [[NSDate date] timeIntervalSinceDate:start];
        double fps = elapsed > 0 ? (double)frameIdx / elapsed : 0;
        printf("✅ face_beauty done: %d frames in %.2fs (%.1f fps) | face batches: %d | smooth=%.2f brighten=%.2f\n",
               frameIdx, elapsed, fps, detectedCount, cfg.smooth, cfg.brighten);
        return 0;
    }
}
