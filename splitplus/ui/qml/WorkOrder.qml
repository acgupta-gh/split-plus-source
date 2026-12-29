import QtQuick
import QtQuick.Controls

// "Put in order": asks before a page order changes, and shows the pages in the order they will go. The
// printed numbers it goes by can be misread, so he looks first. `openFor(row)` = a row of the rescan list;
// an order that cannot be made says why (app.workPages.orderOf) and no box opens.
WorkAsk {
    id: root
    objectName: "workOrderBox"
    property var work: app.workPages
    property int row: -1
    property int bookKey: 0
    property var pages: []                   // [{page, printed, moved}] in the new order
    readonly property int most_: 8
    readonly property int shown: Math.min(pages.length, most_)

    // Asked for by a Python signal: opened when that call is over. Pictures made while Python still holds
    // its lock can stop the window for good (12 Dec 2026, tests/test_listmodel_freeze.py).
    function openFor(r) { Qt.callLater(root.show, r) }
    function show(r) {
        const got = work.orderOf(r)
        if (!got || got.length === 0) return
        row = r
        bookKey = app.bookKey
        pages = got
        open()
    }
    // Another book in front: the row would be one of that book. (A list changed meanwhile: orderYes says so.)
    readonly property int bookNow: app.bookKey
    onBookNowChanged: if (visible && bookNow !== bookKey) close()
    onMainPressed: work.orderYes(row)

    most: Math.max(560, Math.min(880, shown * 101 + 40))
    heading: "Put these pages in this order in the chapter's file?"
    text: "Look at the pages first: a printed number can be misread. Only the files that are written change, never your book file. Ctrl+Z puts the order back."
    main: "Put in this order"
    second: "Cancel"

    Flow {
        readonly property int places: root.shown + (root.pages.length > root.most_ ? 1 : 0)
        // on one line, else on two of about the same length
        width: parent.width + 10 >= places * 101 ? parent.width : Math.min(parent.width, Math.ceil(places / 2) * 101)
        spacing: 10
        Repeater {
            model: root.most_                // a fixed row of places, never one that grows while pictures load
            delegate: Item {
                id: place
                required property int index
                readonly property var p: root.pages[index] || ({})
                visible: index < root.shown
                width: 91
                height: 164
                WorkThumb {
                    objectName: "workOrderPage_" + place.index
                    x: 1; y: 1
                    width: 89
                    height: 120
                    cleaned: false
                    page: place.p.page || 0
                    live: root.visible
                    maps: ({turns: app.pageTurns, cleans: app.pageCleans, sources: app.pageSources, tilts: app.pageTilts})
                }
                Text {
                    objectName: "workOrderText_" + place.index
                    y: 125
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    text: (place.p.page || "") + (place.p.printed ? ",\nprinted " + place.p.printed : "")
                    font.family: Press.font
                    font.pixelSize: Press.small
                    font.weight: place.p.moved ? Font.DemiBold : Font.Normal
                    color: Press.ink
                }
            }
        }
        Text {
            objectName: "workOrderMore"
            visible: root.pages.length > root.most_
            height: 122
            verticalAlignment: Text.AlignVCenter
            text: "and " + (root.pages.length - root.most_) + " more"
            font.family: Press.font
            font.pixelSize: Press.body
            color: Press.ink2
        }
    }
}
