#import <Cocoa/Cocoa.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include <stdlib.h>
#include <string.h>

// Called on Unity's main thread. Ownership of the returned UTF-8 string passes to C#.
__attribute__((visibility("default")))
char *HindsightChooseVideo(void) {
    @autoreleasepool {
        NSOpenPanel *panel = [NSOpenPanel openPanel];
        panel.title = @"Upload football footage";
        panel.canChooseDirectories = NO;
        panel.allowsMultipleSelection = NO;
        NSMutableArray<UTType *> *types = [NSMutableArray array];
        for (NSString *extension in @[@"mp4", @"mov", @"m4v", @"avi", @"mkv"]) {
            UTType *type = [UTType typeWithFilenameExtension:extension];
            if (type != nil) [types addObject:type];
        }
        panel.allowedContentTypes = types;
        if ([panel runModal] != NSModalResponseOK) return NULL;
        return strdup(panel.URL.path.UTF8String);
    }
}

__attribute__((visibility("default")))
void HindsightFreePath(char *path) { free(path); }
