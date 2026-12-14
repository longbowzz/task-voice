// Native macOS form. Invoked by preferences.py; stdout is a private pipe,
// never forward this script's output to the agent or invoke it directly.
ObjC.import('Cocoa');

function run(argv) {
    const initial = JSON.parse(argv[0] || '{}');
    const app = $.NSApplication.sharedApplication;
    app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
    // Standalone osascript apps have no Edit menu, so responder-chain
    // shortcuts need to be installed explicitly (also for secure fields).
    const menu = $.NSMenu.alloc.initWithTitle('Main');
    const editItem = $.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('编辑', '', '');
    const editMenu = $.NSMenu.alloc.initWithTitle('编辑');
    function editAction(title, action, shortcut, modifiers) {
        const item = $.NSMenuItem.alloc.initWithTitleActionKeyEquivalent(title, action, shortcut);
        item.keyEquivalentModifierMask = modifiers;
        editMenu.addItem(item);
    }
    editAction('剪切', 'cut:', 'x', $.NSEventModifierFlagCommand);
    editAction('复制', 'copy:', 'c', $.NSEventModifierFlagCommand);
    editAction('粘贴', 'paste:', 'v', $.NSEventModifierFlagCommand);
    editAction('全选', 'selectAll:', 'a', $.NSEventModifierFlagCommand);
    editAction('粘贴（Ctrl-V）', 'paste:', 'v', $.NSEventModifierFlagControl);
    editItem.submenu = editMenu;
    menu.addItem(editItem);
    app.mainMenu = menu;
    const alert = $.NSAlert.alloc.init;
    alert.messageText = '配置远程语音';
    alert.informativeText = '火山引擎 · Seed TTS 2.0\n播报文本会发送至供应商，可能产生费用。保存不会发起语音请求。';
    alert.addButtonWithTitle('保存');
    alert.addButtonWithTitle('取消');
    const view = $.NSView.alloc.initWithFrame($.NSMakeRect(0, 0, 500, 160));
    ObjC.registerSubclass({
        name: 'TaskVoiceLinks', superclass: 'NSObject',
        methods: {
            'openVoices:': {types: ['void', ['id']], implementation: function(sender) {
                $.NSWorkspace.sharedWorkspace.openURL($.NSURL.URLWithString('https://console.volcengine.com/speech/new/voices?projectName=default'));
            }},
            'openKeys:': {types: ['void', ['id']], implementation: function(sender) {
                $.NSWorkspace.sharedWorkspace.openURL($.NSURL.URLWithString('https://console.volcengine.com/speech/new/setting/apikeys?projectName=default'));
            }}
        }
    });
    const linkTarget = $.TaskVoiceLinks.alloc.init;
    function link(text, action, y) {
        const button = $.NSButton.alloc.initWithFrame($.NSMakeRect(370, y, 130, 26));
        button.title = text;
        button.bezelStyle = $.NSBezelStyleRounded;
        button.target = linkTarget;
        button.action = action;
        view.addSubview(button);
    }
    link('打开音色库', 'openVoices:', 104);
    link('获取 API Key', 'openKeys:', 38);
    function label(text, y) {
        const field = $.NSTextField.labelWithString(text);
        field.frame = $.NSMakeRect(0, y, 420, 22);
        view.addSubview(field);
    }
    label('音色 speaker ID（从火山控制台复制）', 136);
    const voice = $.NSTextField.alloc.initWithFrame($.NSMakeRect(0, 104, 360, 26));
    voice.stringValue = initial.voice || '';
    view.addSubview(voice);
    label(initial.hasCredential ? 'API Key（留空保留已有密钥）' : 'API Key（隐藏输入，仅保存至本机）', 70);
    const key = $.NSSecureTextField.alloc.initWithFrame($.NSMakeRect(0, 38, 360, 26));
    view.addSubview(key);
    label('密钥不写入聊天、命令行参数或配置结果。', 2);
    voice.nextKeyView = key;
    alert.accessoryView = view;
    alert.window.initialFirstResponder = voice;
    app.activateIgnoringOtherApps(true);
    const result = alert.runModal;
    if (Number(result) !== 1000) return JSON.stringify({cancelled: true});
    return JSON.stringify({voice: ObjC.unwrap(voice.stringValue), api_key: ObjC.unwrap(key.stringValue)});
}
