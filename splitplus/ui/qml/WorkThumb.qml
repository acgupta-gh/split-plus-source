import QtQuick
import QtQuick.Window

// One page of the book in the new screens, as it will be exported (turned, straightened, cleaned, or
// the rescan that stands in for it). It fits whole into the frame it is given and keeps its own
// shape, wide pages too. What is put inside lies on the page itself, so a place on the paper is a
// place on the page. A page still being drawn shows blank paper, or its own small picture enlarged
// (`small`), never the page that stood there before.
Item {
    id: root
    property int page: 0
    property int turn: -1                    // -1 = as in force, else degrees to try out
    property bool cleaned: true              // drawn as the export cleans it; not for the small ones
    property var maps: ({})                  // {turns, cleans, sources, tilts}, read from the app once by the parent
    property bool wait: false                // others are drawn first
    property bool live: true                 // false (screen hidden): what is there stays, nothing new is drawn
    property string small: ""                // address of the same page already drawn small
    property int smallAsk: 0
    property bool leftOut: false
    property bool asBook: false              // the book's own page, whatever was changed on it or stands in its place
    property int ring: 0                     // width of the ring of the page in front
    property real alongX: 0.5                // 0 = at the left of the frame, 0.5 = in the middle
    property string blank: ""                // no page: what the empty frame says
    readonly property alias paper: paper
    readonly property bool ready: pic.visible
    readonly property bool shown: pic.visible || under.visible
    // there is nothing more to wait for: it is shown, or it cannot be drawn
    readonly property bool seen: page <= 0 || shown || use === want && (want === "" || pic.status === Image.Error)
    readonly property bool busy: root.live && root.want !== "" && !pic.visible
    readonly property string address: root.use
    readonly property alias ask: root.asked
    default property alias over: overlay.data

    readonly property int turnNow: turnOf(page)
    readonly property bool quarter: turnNow === 90 || turnNow === 270
    readonly property string want: addressOf(page)
    function turnOf(n) { return turn >= 0 ? turn % 360 : ((maps.turns || {})[String(n)] || 0) }
    function addressOf(n) {
        if (n <= 0 || !app.bookKey)
            return ""
        if (asBook) return "image://pages/" + app.bookKey + "/" + n + "?book=1"
        const key = String(n), q = [], turned = turnOf(n)
        const src = (maps.sources || {})[key] || "", tilt = (maps.tilts || {})[key] || 0
        if (turned) q.push("rot=" + turned)
        if (cleaned && (maps.cleans || {})[key]) q.push("clean=1")
        if (src !== "") q.push("src=" + encodeURIComponent(src))
        if (tilt !== 0) q.push("tilt=" + tilt)
        return "image://pages/" + app.bookKey + "/" + n + (q.length ? "?" + q.join("&") : "")
    }
    // The page is drawn to the height asked for BEFORE it is turned, so a page turned a quarter gets
    // it as its width. In steps of 100, and only once a window being resized stands still.
    readonly property int asking: Math.max(100, Math.ceil((quarter ? width : height) * Screen.devicePixelRatio / 100) * 100)
    property int asked: 100
    property string use: ""
    property bool growing: false             // the same page is being drawn again, larger: the one there stays
    property real last: 0.75                 // the shape of the page shown last: the best guess for the next
    readonly property real aspect: pic.visible ? pic.implicitWidth / pic.implicitHeight
                                   : under.visible ? under.implicitWidth / under.implicitHeight : last

    // Called once everything of one change has arrived, so an address that lasts for a moment only
    // (another book, the page not told yet) is never drawn.
    function settle() {
        if (!live || use === want)
            return
        if (wait && want !== "") {
            use = ""
            return
        }
        growing = false
        if (asked !== asking) {
            use = ""
            asked = asking
        }
        use = want
    }
    onWantChanged: Qt.callLater(settle)
    onWaitChanged: Qt.callLater(settle)
    onLiveChanged: Qt.callLater(settle)
    onAskingChanged: if (use !== "") still.restart()
    onAspectChanged: if (shown) last = aspect
    Component.onCompleted: Qt.callLater(settle)
    Timer { id: still; interval: 400; onTriggered: { root.growing = pic.visible; root.asked = root.asking } }

    Item {
        id: paper
        width: Math.round(Math.min(root.width, root.height * root.aspect))
        height: Math.round(Math.min(root.height, root.width / root.aspect))
        x: Math.round((root.width - width) * root.alongX)

        Rectangle { visible: root.page > 0; x: -2; y: 1; width: parent.width + 4; height: parent.height + 4; radius: 3; color: "#12000000" }
        Rectangle { visible: root.page > 0; anchors.fill: parent; anchors.margins: -1; color: root.shown ? "#2e000000" : Press.line }
        Rectangle {
            visible: root.page > 0
            anchors.fill: parent
            color: Press.paper
        }
        Image {
            id: under
            anchors.fill: parent
            visible: status === Image.Ready && !pic.visible
            source: root.live && root.want !== "" && !pic.visible ? root.small : ""
            sourceSize.height: root.smallAsk
            asynchronous: true
            opacity: root.leftOut ? 0.25 : 1
        }
        Image {
            id: pic
            objectName: "workPicture"
            anchors.fill: parent
            visible: (status === Image.Ready || root.growing) && root.use === root.want && root.want !== ""
            source: root.use
            sourceSize.height: root.asked
            retainWhileLoading: root.growing
            onStatusChanged: if (status === Image.Ready) root.growing = false
            asynchronous: true
            mipmap: root.height < 200
            opacity: root.leftOut ? 0.25 : 1
        }
        Rectangle { visible: Press.dark && root.page > 0; anchors.fill: parent; color: "#1a000000" }
        Item { id: overlay; anchors.fill: parent; visible: root.page > 0 }
        Rectangle {
            visible: root.ring > 0 && root.page > 0
            anchors.fill: parent
            anchors.margins: -root.ring
            color: "transparent"
            border.width: root.ring
            border.color: Press.accent
        }
    }
    Rectangle {                              // no page here: an empty frame that says why
        visible: root.page <= 0
        anchors.fill: parent
        radius: Press.radius
        color: "transparent"
        border.color: Press.line
        Text {
            anchors.centerIn: parent
            width: parent.width - 24
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: root.blank
            font.family: Press.font
            font.pixelSize: Press.small
            color: Press.ink2
        }
    }
}
