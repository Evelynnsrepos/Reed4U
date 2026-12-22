import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// `r4u look`: a glass box waits in the corner, morphs around the paragraph under the pointer and
// reads it on click (shift+click: from there to the end). Esc or right click closes.
// R4U_SHOT is the screenshot taken just before (`grim`), R4U_OUTPUT the monitor it shows.
ShellRoot {
    id: root
    readonly property string shot: Quickshell.env("R4U_SHOT")
    readonly property string output: Quickshell.env("R4U_OUTPUT") || ""
    // the Read4U theme (`r4u theme`): colors, corner radius and font, chosen by look.py
    readonly property var t: {
        try { return JSON.parse(Quickshell.env("R4U_THEME") || "{}"); } catch (e) { return {}; }
    }
    function c(key, fallback, alpha) {
        const v = Qt.lighter(root.t[key] || fallback, 1.0);  // string -> color
        return alpha === undefined ? v : Qt.rgba(v.r, v.g, v.b, alpha);
    }
    property var paras: []
    property bool ready: false

    function say(text) {
        Quickshell.execDetached(["sh", "-c", "printf '%s' \"$1\" | r4u", "r4u-look", text]);
        Qt.quit();
    }

    Process {
        running: true
        command: ["r4u", "look", "--ocr", root.shot]
        stdout: StdioCollector {
            onStreamFinished: { try { root.paras = JSON.parse(text); } catch (e) {} }
        }
        onExited: root.ready = true
    }
    Timer { running: root.ready && root.paras.length === 0; interval: 2500; onTriggered: Qt.quit() }

    PanelWindow {
        id: win
        screen: {
            const all = Quickshell.screens;
            for (let i = 0; i < all.length; i++) if (all[i].name === root.output) return all[i];
            return all[0];
        }
        anchors { top: true; bottom: true; left: true; right: true }
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        WlrLayershell.namespace: "read4u-look"

        // screenshot pixels per logical pixel (the output's scale)
        readonly property real k: frost.implicitWidth > 0 ? frost.implicitWidth / width : 1
        property int hit: -1

        function find(mx, my) {
            const x = mx * k, y = my * k, pad = 8 * k;
            for (let i = 0; i < root.paras.length; i++) {
                const p = root.paras[i];
                if (x >= p.x - pad && x <= p.x + p.w + pad && y >= p.y - pad && y <= p.y + p.h + pad) return i;
            }
            return -1;
        }

        Item {
            anchors.fill: parent
            focus: true
            Keys.onEscapePressed: Qt.quit()

            // the screenshot, only seen through the glass (frosted while it rests in the corner)
            Image { id: frost; source: "file://" + root.shot; width: win.width; height: win.height }
            ShaderEffectSource {
                id: under
                sourceItem: frost
                hideSource: true
                sourceRect: Qt.rect(glass.x, glass.y, glass.width, glass.height)
                width: glass.width; height: glass.height  // without a size there is nothing to blur
                visible: false
            }

            Item {
                id: glass
                readonly property var p: win.hit >= 0 ? root.paras[win.hit] : null
                readonly property real radius: Math.min(root.t.radius ?? 12, p ? 12 : height / 2)
                x: p ? p.x / win.k - 10 : win.width - 76
                y: p ? p.y / win.k - 8 : win.height - 76
                width: p ? p.w / win.k + 20 : 52
                height: p ? p.h / win.k + 16 : 52
                // springs, so the box flows from one paragraph to the next like liquid
                Behavior on x { SpringAnimation { spring: 4; damping: 0.32; epsilon: 0.25 } }
                Behavior on y { SpringAnimation { spring: 4; damping: 0.32; epsilon: 0.25 } }
                Behavior on width { SpringAnimation { spring: 3.2; damping: 0.3; epsilon: 0.25 } }
                Behavior on height { SpringAnimation { spring: 3.2; damping: 0.3; epsilon: 0.25 } }

                Rectangle { id: mask; anchors.fill: parent; radius: glass.radius; visible: false; layer.enabled: true }
                MultiEffect {
                    anchors.fill: parent
                    source: under
                    blurEnabled: true; blur: 1; blurMax: 40
                    autoPaddingEnabled: false  // padding would let the blur spill past the edge
                    saturation: 0.25; brightness: 0.06
                    maskEnabled: true; maskSource: mask
                    opacity: glass.p ? 0 : 1  // over text it turns clear, so the text stays readable
                    Behavior on opacity { NumberAnimation { duration: 180 } }
                }
                Rectangle {  // a light tint and a soft, low shadow
                    anchors.fill: parent
                    radius: glass.radius
                    color: root.c("card", "#ffffff", glass.p ? 0.05 : 0.16)
                    Behavior on color { ColorAnimation { duration: 180 } }
                    layer.enabled: true
                    layer.effect: MultiEffect { shadowEnabled: true; shadowBlur: 1; shadowOpacity: 0.16; shadowVerticalOffset: 6 }
                }
                // rim light: a 1px edge, bright at the top, almost gone at the sides, a hint of accent below
                Rectangle {
                    id: rimFill
                    anchors.fill: parent; radius: glass.radius
                    visible: false; layer.enabled: true
                    gradient: Gradient {
                        GradientStop { position: 0; color: Qt.rgba(1, 1, 1, 0.5) }
                        GradientStop { position: 0.35; color: Qt.rgba(1, 1, 1, 0.07) }
                        GradientStop { position: 0.75; color: Qt.rgba(1, 1, 1, 0.04) }
                        GradientStop { position: 1; color: root.c("accent", "#ffffff", 0.3) }
                    }
                }
                Item {
                    id: rimHole
                    anchors.fill: parent
                    visible: false; layer.enabled: true
                    Rectangle { anchors { fill: parent; margins: 1 } radius: Math.max(0, glass.radius - 1) }
                }
                MultiEffect {
                    anchors.fill: parent
                    source: rimFill
                    maskEnabled: true; maskSource: rimHole; maskInverted: true
                }
                Text {
                    anchors.centerIn: parent
                    visible: !glass.p
                    text: "Aa"
                    color: root.c("text", "white")
                    font { pixelSize: 17; bold: true; family: root.t.font || "sans-serif" }
                    SequentialAnimation on opacity {  // breathes while the screen is being read
                        running: !root.ready; loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 }
                    }
                }
            }

            Rectangle {  // a short hint next to the resting glass
                visible: win.hit < 0
                anchors { right: glass.left; rightMargin: 10; verticalCenter: glass.verticalCenter }
                width: hint.implicitWidth + 20; height: 30; radius: Math.min(root.t.radius ?? 15, 15)
                color: root.c("card", "#000000", 0.72)
                border.color: Qt.rgba(1, 1, 1, 0.12)
                Text {
                    id: hint
                    anchors.centerIn: parent
                    color: root.c("text", "white")
                    font.family: root.t.font || "sans-serif"
                    text: !root.ready ? "Reading the screen…"
                        : root.paras.length ? "Point at text · click reads · shift+click reads on · Esc"
                        : "No text found here"
                }
            }

            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                cursorShape: win.hit >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                onPositionChanged: mouse => win.hit = win.find(mouse.x, mouse.y)
                onClicked: mouse => {
                    if (mouse.button === Qt.RightButton) return Qt.quit();
                    if (win.hit < 0) return;
                    const from = mouse.modifiers & Qt.ShiftModifier ? root.paras.slice(win.hit) : [root.paras[win.hit]];
                    root.say(from.map(p => p.text).join("\n\n"));
                }
            }
        }
    }
}
