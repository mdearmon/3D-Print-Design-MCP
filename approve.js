// Run by the macOS JXA interpreter. The render is displayed inside the approval prompt.
ObjC.import("AppKit");

function run(argv) {
    const app = $.NSApplication.sharedApplication;
    app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
    const image = $.NSImage.alloc.initWithContentsOfFile($(argv[0]));
    const view = $.NSImageView.alloc.initWithFrame($.NSMakeRect(0, 0, 720, 280));
    view.setImage(image);
    view.setImageScaling($.NSImageScaleProportionallyUpOrDown);

    const alert = $.NSAlert.alloc.init;
    alert.setMessageText($("Approve 3D Design exports?"));
    alert.setInformativeText($(argv[1]));
    alert.setAccessoryView(view);
    const cancel = alert.addButtonWithTitle($("Cancel"));
    cancel.setKeyEquivalent($("\r"));
    const approve = alert.addButtonWithTitle($("Approve"));
    approve.setKeyEquivalent($(""));
    app.activateIgnoringOtherApps(true);
    return alert.runModal === $.NSAlertSecondButtonReturn ? "approved" : "cancelled";
}
