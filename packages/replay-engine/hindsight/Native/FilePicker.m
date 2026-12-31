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

// 0 selects a destination or previously exported folder. 1 selects a
// breakdown CSV. Video selection reuses the existing movie picker.
__attribute__((visibility("default")))
char *HindsightChooseMeetingPath(int kind) {
    @autoreleasepool {
        NSOpenPanel *panel = [NSOpenPanel openPanel];
        panel.title = kind == 0 ? @"Choose meeting folder" : @"Choose breakdown CSV";
        panel.canChooseDirectories = kind == 0;
        panel.canChooseFiles = kind != 0;
        panel.canCreateDirectories = kind == 0;
        panel.allowsMultipleSelection = NO;
        if (kind != 0) panel.allowedContentTypes = @[UTTypeCommaSeparatedText];
        if ([panel runModal] != NSModalResponseOK) return NULL;
        return strdup(panel.URL.path.UTF8String);
    }
}
