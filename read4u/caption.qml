import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// `r4u caption`: the sentence being read in a strip at the bottom of the screen, the current word marked.
// Click pauses, right click stops. It never takes the keyboard and goes away when the reading ends.
// R4U_WAIT: a hotkey was just pressed, so it says that Read4U is getting ready until the voice starts. R4U_BRIEF: only
// that, not the sentences. R4U_NOTE: only this message, for a moment.
ShellRoot {
    id: root
    readonly property string output: Quickshell.env("R4U_OUTPUT") || ""
    readonly property var t: {
        try { return JSON.parse(Quickshell.env("R4U_THEME") || "{}"); } catch (e) { return {}; }
    }
    property var st: ({})
    readonly property string note: Quickshell.env("R4U_NOTE") || ""
    readonly property bool brief: !!Quickshell.env("R4U_BRIEF")
    property bool waiting: !!Quickshell.env("R4U_WAIT") && !note  // for the reading to begin
    property bool heard: false  // the voice has started
    readonly property bool busy: waiting || (st.speaking === true && !heard)
    onStChanged: {
        if (st.speaking) waiting = false;
        heard = st.speaking === true && (heard || !st.loading);
        if (brief && heard) Qt.quit();
    }
    Timer { running: !!root.note; interval: 2500; onTriggered: Qt.quit() }

    function text() {  // the sentence as rich text, with the word being said in the accent color
        if (root.note || root.busy) return root.note || "Getting ready…";
        const esc = w => w.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        return (root.st.current || "").split(/\s+/).filter(w => w).map((w, i) =>
            i === root.st.word ? `<font color="${root.t.accent || "#ffd54a"}"><u>${esc(w)}</u></font>` : esc(w)).join(" ");
    }

    Process {
        running: !root.note
        command: ["r4u", "follow"].concat(root.waiting ? ["--wait"] : [])
        stdout: SplitParser { onRead: line => { try { root.st = JSON.parse(line); } catch (e) {} } }
        onExited: Qt.quit()
    }

    FontLoader { id: dyslexic; source: Quickshell.env("READ4U_OPENDYSLEXIC") ? "file://" + Quickshell.env("READ4U_OPENDYSLEXIC") : "" }

    PanelWindow {
        id: win
        screen: {
            const all = Quickshell.screens;
            for (let i = 0; i < all.length; i++) if (all[i].name === root.output) return all[i];
            return all[0];
        }
        visible: !!root.note || root.waiting || root.st.speaking === true
        anchors.bottom: true
        margins.bottom: 48
        exclusionMode: ExclusionMode.Ignore
        implicitWidth: box.width
        implicitHeight: box.height
        color: "transparent"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        WlrLayershell.namespace: "read4u-caption"

        Rectangle {
            id: box
            width: Math.min(label.implicitWidth, win.screen.width * 0.62) + 48
            height: label.height + 28
            radius: Math.min(root.t.radius ?? 16, 20)
            color: root.t.card || "#202020"
            border.color: root.t.line || "#444444"
            opacity: root.st.paused ? 0.75 : 1
            Text {
                id: label
                anchors.centerIn: parent
                width: Math.min(implicitWidth, win.screen.width * 0.62)
                wrapMode: Text.Wrap
                textFormat: Text.StyledText
                text: root.text()
                color: root.t.text || "white"
                lineHeight: 1.15
                SequentialAnimation on opacity {  // breathes until the voice starts
                    running: root.busy; loops: Animation.Infinite
                    onStopped: label.opacity = 1
                    NumberAnimation { to: 0.5; duration: 600 } NumberAnimation { to: 1; duration: 600 }
                }
                font {
                    pixelSize: root.t.size || 26
                    family: root.t.captionFont === "OpenDyslexic" && dyslexic.status === FontLoader.Ready ? dyslexic.name
                        : root.t.captionFont || root.t.font || "sans-serif"
                }
            }
            MouseArea {
                anchors.fill: parent
                enabled: root.st.speaking === true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                onClicked: mouse => Quickshell.execDetached(["r4u", mouse.button === Qt.RightButton ? "stop" : root.st.paused ? "resume" : "pause"])
            }
        }
    }
}
