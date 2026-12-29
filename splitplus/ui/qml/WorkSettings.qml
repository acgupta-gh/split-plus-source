import QtQuick
import QtQuick.Controls
import QtQuick.Templates as T

// The settings of the new screens, all in one place (they were the Output tab, its More panel and Review's
// part names): six groups at the left, one of them at the right. Every setting is written the moment it is
// changed, by the same calls as in the old screens, so there is nothing to keep and nothing to lose on the
// way out. `app` holds the settings; `app.outputSettings` (settingsvm.py) only what `app` does not offer.
//   done()       he is ready (the button, or Esc): back to where this was opened from
//   ask(what)    only the window has a folder picker: "chooseFolder", "chooseChapterFolder"
//   settle()     whoever takes this away calls it first: a half-typed list of names is kept
Rectangle {
    id: root
    objectName: "workSettings"
    color: Press.bg
    focus: true
    property int group: 0
    readonly property bool typing: names.activeFocus
    readonly property var vm: app.outputSettings
    readonly property var groups: ["Where files go", "File names", "What is written", "Inside each file", "Quality and size", "Look"]
    signal done()
    signal ask(string what)

    function settle() { root.forceActiveFocus() }        // leaving the box keeps it
    function takeKeys() { if (!typing) root.forceActiveFocus() }
    function show(i) {
        settle()
        group = Math.max(0, Math.min(groups.length - 1, i))
        flick.contentY = 0
    }
    Component.onCompleted: { vm.refresh(); root.forceActiveFocus() }
    Component.onDestruction: names.keep()
    onVisibleChanged: {
        if (visible) vm.refresh()
        else names.keep()
    }

    // ---- the keys
    property bool byKey: false               // the ring is for whoever uses the keys
    function controls() {
        const out = []
        const walk = (item) => {
            if (!item.visible || !item.enabled) return
            if (item.isSetting === true) { out.push(item); return }
            for (const c of item.children) walk(c)
        }
        walk(body)
        return out
    }
    function current() {
        const at = root.Window.activeFocusItem
        return controls().find((c) => c === at || c.box === at) || null
    }
    // Tab goes round: the groups, then each setting of the one shown
    function move(by) {
        byKey = true
        const all = controls(), now = all.indexOf(current())
        const to = now < 0 ? (by > 0 ? 0 : all.length - 1) : now + by
        if (to < 0 || to >= all.length) { root.forceActiveFocus(); return }
        all[to].forceActiveFocus(by > 0 ? Qt.TabFocusReason : Qt.BacktabFocusReason)
        const y = all[to].mapToItem(body, 0, 0).y
        if (y - 24 < flick.contentY) flick.contentY = Math.max(0, y - 40)
        else if (y + all[to].height + 40 > flick.contentY + flick.height)
            flick.contentY = Math.min(flick.contentHeight - flick.height, y + all[to].height + 40 - flick.height)
    }
    function scroll(by) { flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, flick.contentY + by)) }
    Keys.onPressed: (ev) => {
        const k = ev.key, held = ev.isAutoRepeat
        if ((ev.modifiers & (Qt.ControlModifier | Qt.AltModifier)) || (k >= Qt.Key_F1 && k <= Qt.Key_F35 && k !== Qt.Key_F10)) return
        ev.accepted = true                   // a letter or Enter must not reach the book behind this page
        if (k === Qt.Key_Escape) { if (!held) root.done() }
        else if (k === Qt.Key_Tab) move(1)
        else if (k === Qt.Key_Backtab) move(-1)
        else if (k === Qt.Key_Up || k === Qt.Key_Down) {
            const by = k === Qt.Key_Up ? -1 : 1
            byKey = true
            if (current() !== null) move(by)
            else show(group + by)
        }
        else if (k === Qt.Key_Right && current() === null) move(1)
        else if (k === Qt.Key_PageUp || k === Qt.Key_PageDown) scroll((k === Qt.Key_PageUp ? -0.8 : 0.8) * flick.height)
        else if (k === Qt.Key_Home) scroll(-1e6)
        else if (k === Qt.Key_End) scroll(1e6)
        else if (k === Qt.Key_Menu || (k === Qt.Key_F10 && (ev.modifiers & Qt.ShiftModifier))) {
            const c = current()
            if (c !== null) openMenu(c.offers(), c, 0, c.height + 4)
            else openMenu([], left, 20, 40)
        }
        else if (k === Qt.Key_F10) ev.accepted = false
    }

    // ---- right-click: what the setting under the pointer can do, then the way out
    property var acts: ({})
    function openMenu(offers, item, x, y) {
        const lines = [], does = {}
        for (const o of offers) {
            const id = "m" + lines.length
            does[id] = o.act
            lines.push({id: id, text: o.text, keys: o.keys || "", on: o.on !== false})
        }
        if (lines.length > 0) lines.push({id: ""})
        does["done"] = () => root.done()
        lines.push({id: "done", text: "Done", keys: "Esc", on: true})
        acts = does
        menu.show(lines, item, x, y)
    }
    WorkMenu {
        id: menu
        objectName: "workSettingsMenu"
        onPicked: (id) => { if (root.acts[id]) root.acts[id]() }
    }
    MouseArea {
        id: under
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: (m) => { root.settle(); if (m.button === Qt.RightButton) root.openMenu([], under, m.x, m.y) }
        onWheel: (w) => w.accepted = true
    }

    // ---- the small pieces of this page
    component Words: Text {
        property bool strong: false
        width: parent ? parent.width : implicitWidth
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere      // a folder's path has no blanks to break at
        font.family: Press.font
        font.pixelSize: strong ? Press.body : Press.small
        font.weight: strong ? Font.DemiBold : Font.Normal
        color: strong ? Press.ink : Press.ink2
    }
    // one setting: its name, its control, what it does. offers(): its lines in the right-click menu
    component Setting: Item {
        id: one
        property string label: ""
        property string about: ""
        property string keys: ""
        property bool stays: false           // its menu is about what is being typed: the keys are not taken away first
        property var offers: () => []
        default property alias control: inside.data
        width: parent ? parent.width : 0
        height: col.height
        MouseArea {
            anchors.fill: parent
            anchors.margins: -10
            onPressed: root.settle()
        }
        MouseArea {                          // over the control: Qt's own buttons swallow a right press
            id: over
            z: 1
            anchors.fill: parent
            anchors.margins: -10
            acceptedButtons: Qt.RightButton
            onPressed: (m) => {
                if (!one.stays) root.settle()
                root.openMenu(one.offers(), over, m.x, m.y)
            }
        }
        Column {
            id: col
            width: parent.width
            spacing: 6
            Row {
                visible: one.label !== ""
                spacing: 8
                Words { width: implicitWidth; strong: true; text: one.label }
                Words { width: implicitWidth; visible: one.keys !== ""; text: one.keys; anchors.baseline: parent.children[0].baseline }
            }
            Column { id: inside; width: parent.width; spacing: 6 }
            Words { visible: one.about !== ""; text: one.about }
        }
    }
    component Tick: Setting {
        id: t
        property bool on: false
        property alias text: tick.text
        property alias tells: tick.about
        property alias tickName: tick.objectName
        signal picked(bool on)
        offers: () => tick.enabled ? tick.offers() : []
        WorkTick { id: tick; width: parent.width; on: t.on; onPicked: (on) => t.picked(on) }
    }
    // two or three choices. `brief` = the words on the buttons, `all` = the choices as the app has them:
    // were they ever not the same number, the app's own words are shown rather than a wrong button
    component Few: Setting {
        id: f
        property var all: []
        property var brief: []
        property int index: 0
        property alias fewName: segs.objectName
        signal picked(int i)
        offers: () => Array.from(segs.options).map((w, i) => ({text: w, keys: i === f.index ? "✓" : "", act: () => { if (i !== f.index) f.picked(i) }}))
        WorkSegments {
            id: segs
            property bool isSetting: true
            property var offers: () => f.offers()
            width: parent.width
            tab: true
            activeFocusOnTab: false          // this page moves the keys itself (move): they never leave it
            options: f.brief.length === f.all.length ? f.brief : f.all
            at: f.index
            onPicked: (id) => f.picked(parseInt(id))
        }
    }
    component Many: Setting {
        id: m
        property var all: []
        property int index: 0
        property alias manyName: pick.objectName
        signal picked(int i)
        offers: () => pick.offers()
        WorkChoice { id: pick; width: Math.min(420, parent.width); name: m.label; options: m.all; index: m.index; onPicked: (i) => m.picked(i) }
    }
    component KeyButton: WorkButton {           // a button Tab can reach
        property bool isSetting: true
        property var offers: () => [{text: text, act: () => clicked()}]
        focusPolicy: Qt.ClickFocus
        compact: true
        Keys.onReturnPressed: (ev) => { if (!ev.isAutoRepeat) clicked() }
        Keys.onEnterPressed: (ev) => { if (!ev.isAutoRepeat) clicked() }
        Rectangle { visible: parent.visualFocus; anchors.fill: parent; anchors.margins: -3; radius: Press.radius + 2; color: "transparent"; border.width: 2; border.color: Press.accent }
    }
    component Folder: Row {                  // a folder's path, whole in its tip
        property alias path: name.text
        property alias pathName: name.objectName
        property real room: 0
        spacing: 8
        height: 28
        WorkIcon { name: "folder"; anchors.verticalCenter: parent.verticalCenter }
        Words {
            id: name
            strong: true
            width: Math.min(implicitWidth, parent.room)
            wrapMode: Text.NoWrap
            elide: Text.ElideMiddle
            anchors.verticalCenter: parent.verticalCenter
            HoverHandler { id: over }
            ToolTip.visible: over.hovered && truncated
            ToolTip.delay: 600
            ToolTip.text: text
        }
    }
    component Trouble: Words { color: Press.unread; visible: text !== "" }

    // ---- left: the groups
    Rectangle {
        id: left
        width: 240
        height: parent.height
        color: Press.panel
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Press.line }
        Column {
            x: 12
            y: 20
            width: parent.width - 25
            spacing: 2
            Repeater {
                model: root.groups.length
                Rectangle {
                    id: tab
                    required property int index
                    readonly property bool on: index === root.group
                    objectName: "workSettingsGroup_" + index
                    width: parent.width
                    height: 32
                    radius: Press.radius
                    color: on ? Press.accentSoft : over2.containsMouse ? Press.hover : "transparent"
                    border.width: on && root.byKey && root.activeFocus ? 2 : 0
                    border.color: Press.accent
                    Accessible.role: Accessible.PageTab
                    Accessible.name: root.groups[index]
                    Accessible.selected: on
                    Accessible.onPressAction: root.show(index)
                    Words {
                        x: 10
                        width: parent.width - 20
                        anchors.verticalCenter: parent.verticalCenter
                        strong: true
                        font.weight: tab.on ? Font.DemiBold : Font.Medium
                        elide: Text.ElideRight
                        wrapMode: Text.NoWrap
                        text: root.groups[tab.index]
                    }
                    MouseArea {
                        id: over2
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onPressed: (m) => { root.byKey = false; root.show(tab.index); if (m.button === Qt.RightButton) root.openMenu([], over2, m.x, m.y) }
                    }
                }
            }
        }
        WorkButton {
            objectName: "workSettingsDone"
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 16; rightMargin: 17 }
            wide: true
            text: "Done"
            keys: "Esc"
            onClicked: { root.settle(); root.done() }
        }
    }

    // ---- right: the settings of the group
    Flickable {
        id: flick
        objectName: "workSettingsScroll"
        anchors { left: left.right; right: parent.right; top: parent.top; bottom: parent.bottom }
        contentWidth: width
        contentHeight: Math.max(height, body.height + 48)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: flick.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

        Column {
            id: body
            x: 24
            y: 24
            width: Math.min(760, flick.width - 48)
            spacing: 24
            Column {
                width: parent.width
                spacing: 2
                Words { text: "Settings"; font.pixelSize: 20; font.weight: Font.Bold; color: Press.ink }
                Words { text: "Saved as you change them, for every book."; font.pixelSize: Press.body }
            }
            Rectangle {
                objectName: "workSettingsHeld"
                visible: root.vm.held !== ""
                width: parent.width
                height: heldWords.implicitHeight + 20
                radius: Press.radius
                color: Press.checkSoft
                border.color: Press.checkLine
                Words { id: heldWords; x: 12; y: 10; width: parent.width - 24; text: root.vm.held; color: Press.ink }
            }

            // -- 0: where files go
            Column {
                visible: root.group === 0
                width: parent.width
                spacing: 26
                Few {
                    label: "Save to"
                    fewName: "workSetOutput"
                    all: ["Beside each book", "One folder"]
                    brief: all
                    index: app.besideBook ? 0 : 1
                    about: (app.besideBook ? "The default: each book's PDFs go into a folder next to the book, named after it."
                                           : "Every book's PDFs go inside this folder. Each book gets its own folder inside.")
                           + (root.vm.examples.folder ? "\nThe book in front goes to: " + root.vm.examples.folder : "")
                    onPicked: (i) => { if (i === 0) app.useBesideBook(); else root.ask("chooseFolder") }
                    offers: () => [{text: "Open the folder", act: () => app.openBookFolder()},
                                   {text: "Another folder…", act: () => root.ask("chooseFolder")},
                                   {text: "Beside each book", keys: app.besideBook ? "✓" : "", act: () => { if (!app.besideBook) app.useBesideBook() }}]
                    Row {
                        visible: !app.besideBook
                        width: parent.width
                        spacing: 12
                        Folder { path: app.outputFolder; pathName: "workSetOutputPath"; room: parent.width - another.width - 40 }
                        KeyButton { id: another; objectName: "workSetOutputAnother"; text: "Another folder…"; onClicked: root.ask("chooseFolder") }
                    }
                    Trouble { objectName: "workSetOutputNote"; text: root.vm.folderNote }
                }
                Tick {
                    text: "Class folders"
                    tickName: "workSetClassFolders"
                    on: app.cocFolders
                    tells: "Only for books named class_WB_type_publisher_year, like 11A_WB_TB_ABC_2025-26: they go into <class>\\<type>\\<book> folders (11A\\TB\\…). Other books are not affected."
                           + (app.besideBook ? " It works only when every book goes into one folder." : "")
                    onPicked: (on) => app.setCocFolders(on)
                }
                Few {
                    label: "Files already there"
                    fewName: "workSetIfSplit"
                    all: app.ifSplitOptions
                    brief: ["Ask me each time", "Keep both", "Replace"]
                    index: app.ifSplitIndex
                    about: "When the book's folder already has files from an earlier split."
                           + (index === 1 ? " The new ones go into a new folder, \"… (2)\"." : index === 2 ? " Files with the same name are replaced." : "")
                    onPicked: (i) => app.setIfSplit(i)
                }
                Tick {
                    text: "Open the folder afterwards"
                    tickName: "workSetOpenAfter"
                    on: app.openAfterExport
                    tells: "When an export finishes, open the book's folder in Explorer."
                    onPicked: (on) => app.setOpenAfterExport(on)
                }
                Setting {
                    label: "Folder for “By chapter”"
                    about: root.vm.chapterRoot === "" ? "Not chosen yet: you are asked the first time chapters are copied or joined."
                                                      : "Chapters of one subject from many books are put together in here: a folder for each subject, and in it one for each chapter."
                    offers: () => [{text: "Open the folder", on: root.vm.chapterRoot !== "", act: () => root.vm.openChapterRoot()},
                                   {text: "Another folder…", act: () => root.ask("chooseChapterFolder")}]
                    Row {
                        width: parent.width
                        spacing: 12
                        Folder { visible: root.vm.chapterRoot !== ""; path: root.vm.chapterRoot; pathName: "workSetChapterRootPath"; room: parent.width - change.width - 40 }
                        KeyButton { id: change; objectName: "workSetChapterRoot"; text: root.vm.chapterRoot === "" ? "Choose a folder…" : "Change…"; onClicked: root.ask("chooseChapterFolder") }
                    }
                    Trouble { text: root.vm.chapterRootNote }
                }
            }

            // -- 1: file names
            Column {
                visible: root.group === 1
                width: parent.width
                spacing: 26
                Many {
                    label: "Chapters"
                    manyName: "workSetNaming"
                    all: app.namingOptions
                    index: app.namingIndex
                    about: "How each chapter file is named. The first keeps the book's own file name in front.\nFor example: " + root.vm.examples.chapter
                    onPicked: (i) => app.setNaming(i)
                }
                Many {
                    label: "Files of the parts"
                    manyName: "workSetPartNaming"
                    all: root.vm.partNamingOptions
                    index: root.vm.partNamingIndex
                    about: (app.partLayoutIndex === 1 ? "Not used now: with a folder for each part, a file is named after its chapter only."
                                                      : "How each part's file is named.") + "\nFor example: " + root.vm.examples.part
                    onPicked: (i) => root.vm.setPartNaming(i)
                }
                Setting {
                    label: "Your part names"
                    stays: names.activeFocus
                    offers: () => names.offers()
                    Rectangle {
                        id: namesFrame
                        property bool isSetting: true
                        property var box: names
                        function offers() { return names.offers() }
                        function forceActiveFocus() { names.forceActiveFocus() }
                        width: Math.min(420, parent.width)
                        height: 196
                        radius: Press.radius
                        color: Press.raised
                        border.width: names.activeFocus ? 2 : 1
                        border.color: names.activeFocus ? Press.accent : Press.line
                        ScrollView {
                            anchors.fill: parent
                            anchors.margins: 3
                            T.TextArea {     // without the style: its frame and its menu are not this look's
                                id: names
                                objectName: "workSetPartNames"
                                property bool isTextBox: true
                                readonly property string saved: root.vm.partNames
                                property string typedFrom: ""
                                function take() { text = saved; typedFrom = saved }
                                function keep() {        // leaving it keeps it, as every box of the new screens
                                    if (text === typedFrom) return
                                    typedFrom = text
                                    root.vm.setPartNames(text)
                                }
                                function offers() {
                                    const some = selectedText !== ""
                                    return [{text: "Cut", keys: "Ctrl+X", on: some, act: () => cut()}, {text: "Copy", keys: "Ctrl+C", on: some, act: () => copy()},
                                            {text: "Paste", keys: "Ctrl+V", on: canPaste, act: () => { forceActiveFocus(); paste() }},
                                            {text: "Select all", keys: "Ctrl+A", act: () => { forceActiveFocus(); selectAll() }}]
                                }
                                persistentSelection: true        // else it is gone while the menu is open
                                Component.onCompleted: take()
                                onSavedChanged: if (!activeFocus || text === typedFrom) take()      // never wipes what is being typed
                                onActiveFocusChanged: {          // its own menu is not leaving it
                                    if (activeFocus || focusReason === Qt.PopupFocusReason) return
                                    keep()
                                    take()
                                    deselect()
                                }
                                Keys.onEscapePressed: { take(); root.settle() }     // the old text back; the next Esc goes back
                                Keys.onTabPressed: root.move(1)
                                Keys.onBacktabPressed: root.move(-1)
                                textFormat: TextEdit.PlainText
                                wrapMode: TextEdit.NoWrap
                                selectByMouse: true
                                font.family: Press.font
                                font.pixelSize: Press.body
                                color: Press.ink
                                selectionColor: Press.accent
                                selectedTextColor: Press.accentInk
                                leftPadding: 8
                                topPadding: 6
                                Accessible.name: "Your part names, one a line"
                            }
                        }
                    }
                    Row {
                        spacing: 10
                        height: 28
                        KeyButton {
                            objectName: "workSetPartNamesDone"
                            isSetting: false
                            focusPolicy: Qt.NoFocus
                            visible: names.activeFocus
                            text: "Keep the names"
                            onClicked: root.settle()
                        }
                        Words {
                            objectName: "workSetPartNamesNote"
                            width: implicitWidth
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.vm.namesNote(names.text) || "One a line. The first nine are on keys 1 to 9."
                        }
                    }
                }
            }

            // -- 2: what is written
            Column {
                visible: root.group === 2
                width: parent.width
                spacing: 26
                Tick {
                    text: "Parts as files"
                    tickName: "workSetParts"
                    on: app.subsectionFiles
                    tells: "Also save each part of a chapter (MCQs, short answers...) as a file of its own. The same as “Chapters and parts” when you export."
                    onPicked: (on) => app.setSubsectionFiles(on)
                }
                Few {
                    label: "Folders for the parts"
                    fewName: "workSetPartLayout"
                    all: app.partLayoutOptions
                    brief: ["A folder for each chapter", "A folder for each part", "Both"]
                    index: app.partLayoutIndex
                    about: "Where the part files go when parts are saved as files. "
                           + ["One folder for each chapter, with its parts.", "One folder for each part, for example MCQs, with a file for each chapter.",
                              "Every part file is there twice: in its chapter's folder and in its part's."][index]
                    onPicked: (i) => app.setPartLayout(i)
                }
                Few {
                    label: "Papers and marking schemes"
                    fewName: "workSetPapers"
                    all: app.layoutOptions
                    brief: ["Two files", "One file", "Two folders"]
                    index: app.layoutIndex
                    about: "Sample-paper books: how papers and their marking schemes are saved. " + (app.layoutOptions[app.layoutIndex] || "") + "."
                    onPicked: (i) => app.setLayout(i)
                }
                Tick {
                    text: "Front pages too"
                    tickName: "workSetFront"
                    on: app.includeFrontMatter
                    tells: "Also export the cover and contents pages as a file."
                    onPicked: (on) => app.setIncludeFrontMatter(on)
                }
                Tick {
                    text: "A folder for each Part of the book"
                    tickName: "workSetPartFolders"
                    enabled: app.partFoldersSupported
                    on: app.partFolders
                    tells: app.partFoldersSupported ? "A book with Parts (Part A, Part B...): one folder for each Part."
                                                    : "One folder for each Part of a book: comes with the next engine update."
                    onPicked: (on) => app.setPartFolders(on)
                }
                Tick {
                    text: "Index file"
                    tickName: "workSetIndex"
                    on: app.indexFile
                    tells: "An Index.pdf and Index.csv listing every file with its title and source pages."
                    onPicked: (on) => app.setIndexFile(on)
                }
            }

            // -- 3: inside each file
            Column {
                visible: root.group === 3
                width: parent.width
                spacing: 26
                Tick {
                    text: "Bookmarks"
                    tickName: "workSetBookmarks"
                    enabled: app.bookmarksSupported
                    on: app.bookmarks
                    tells: "A clickable outline in every file: its parts (MCQs, answers...), or the paper and its marking scheme."
                    onPicked: (on) => app.setBookmarks(on)
                }
                Tick {
                    text: "Searchable text"
                    tickName: "workSetSearchable"
                    on: app.searchableText
                    tells: "Adds invisible text to scanned pages so they can be searched. Takes about 0.1 to 0.3 s a page."
                    onPicked: (on) => app.setSearchableText(on)
                }
                Few {
                    label: "A page two chapters share"
                    fewName: "workSetMidPage"
                    all: app.midPageOptions
                    brief: ["Cut at the line", "Whole in both"]
                    index: app.midPageIndex
                    about: "When a chapter starts part-way down a page: cut the page at the line (text stays selectable), or put the whole page in both files."
                    onPicked: (i) => app.setMidPage(i)
                }
            }

            // -- 4: quality and size
            Column {
                visible: root.group === 4
                width: parent.width
                spacing: 26
                Many {
                    label: "Quality"
                    manyName: "workSetQuality"
                    all: app.presetOptions
                    index: app.presetIndex
                    about: app.presetMeaning
                    onPicked: (i) => app.setPreset(i)
                }
                Few {
                    label: "Smaller files"
                    fewName: "workSetCompression"
                    all: app.compressionOptions
                    brief: all
                    index: app.compressionIndex
                    about: app.compressionMeaning
                    onPicked: (i) => app.setCompression(i)
                }
                Many {
                    label: "Size limit"
                    manyName: "workSetSize"
                    all: app.sizeCapOptions
                    index: app.sizeCapIndex
                    about: "For WhatsApp or e-mail: bigger chapters are split into Part 1, Part 2…"
                    onPicked: (i) => app.setSizeCap(i)
                }
            }

            // -- 5: look
            Column {
                visible: root.group === 5
                width: parent.width
                Few {
                    label: "Light or dark"
                    keys: "Ctrl+Shift+L"
                    fewName: "workSetLook"
                    all: ["Light", "Dark"]
                    brief: all
                    index: app.darkLook ? 1 : 0
                    about: "How the window looks. The files are not changed by it."
                    onPicked: (i) => app.setDarkLook(i === 1)
                }
            }
        }
    }
}
