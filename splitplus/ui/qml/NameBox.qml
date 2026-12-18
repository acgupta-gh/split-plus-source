import QtQuick
import QtQuick.Controls

// A part's name (18 Dec 2026): typing offers the ONE list of part names under the box.
// Down / Up pick one, Enter or a click takes it. When what he typed is close to a list name
// ("Asserson Reasoning Question"), that name is picked already, so Enter saves the list's
// spelling and no typo goes into file names; a name of his own is saved as typed.
// vm: has nameChoices(text) and nameHint(text). save(name) when it is put right; done()
// when the box gives the keys back (Enter, Esc).
TextBox {
    id: box
    property string saved: ""
    property var vm: null
    property var choices: []
    property int pick: -1
    signal save(string name)
    signal done()

    text: saved
    onSavedChanged: text = saved
    font.pixelSize: 14

    function refresh() {
        if (!vm || !activeFocus) { choices = []; pick = -1; list.close(); return }
        choices = vm.nameChoices(text)
        const near = text !== saved ? vm.nameHint(text) : ""
        pick = near !== "" ? choices.indexOf(near) : -1
        if (choices.length > 0) list.open(); else list.close()
    }
    function commit(name) {
        list.close()
        if (name !== saved) save(name)
        text = saved                  // a name that was refused: the old one again
    }
    onTextEdited: refresh()
    onActiveFocusChanged: {
        if (activeFocus) { refresh(); return }
        list.close()
        if (text !== saved && enabled) commit(text)
    }
    Keys.onDownPressed: { if (choices.length > 0) { pick = Math.min(choices.length - 1, pick + 1); list.open() } }
    Keys.onUpPressed: pick = Math.max(-1, pick - 1)
    Keys.onReturnPressed: { commit(pick >= 0 && list.visible ? choices[pick] : text); done() }
    Keys.onEnterPressed: { commit(pick >= 0 && list.visible ? choices[pick] : text); done() }
    Keys.onEscapePressed: {
        if (list.visible) { list.close(); return }
        text = saved
        done()
    }

    Popup {
        id: list
        objectName: box.objectName + "List"
        y: box.height + 2
        width: Math.max(box.width, 180)
        padding: 3
        focus: false
        closePolicy: Popup.CloseOnPressOutsideParent
        background: Rectangle { radius: 6; color: Theme.card; border.color: Theme.line }
        contentItem: ListView {
            implicitHeight: contentHeight
            interactive: false
            model: box.choices
            delegate: ItemDelegate {
                id: choice
                required property int index
                required property string modelData
                objectName: list.objectName + index
                width: ListView.view.width
                height: 28
                focusPolicy: Qt.NoFocus          // a click must not take the keys from the box
                highlighted: index === box.pick
                contentItem: Label {
                    text: choice.modelData + (choice.index === box.pick && box.text !== choice.modelData ? "   (Enter)" : "")
                    font.pixelSize: 13
                    color: Theme.text
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: { box.commit(choice.modelData); box.done() }
            }
        }
    }
}
