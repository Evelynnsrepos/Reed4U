import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// `r4u look`: on every monitor a glass box waits in the corner, morphs around the paragraph under the pointer and
// reads it on click (shift+click: from there to the end), marking the sentence and the word being read.
// Dragging draws a box, like a screenshot of an area, and reads the text in it. R4U_BOX (`r4u box`): only that,
// and it closes once that is read. R4U_WATCH (`r4u watch`): the box is only drawn here, watch.py reads it.
// R4U_COMIC (`r4u comic`): the speech bubbles of a comic instead of paragraphs, read from the first one on right away.
// While it reads: space pauses, the arrows skip, a click elsewhere reads that. Esc stops and closes,
// right click closes and lets it read on.
// Each monitor is photographed (`grim`) just before its window shows, into the folder R4U_SHOT.
ShellRoot {
    id: root
    readonly property string shot: Quickshell.env("R4U_SHOT")
    // the Read4U theme (`r4u theme`): colors, corner radius and font, chosen by look.py
    readonly property var t: {
        try { return JSON.parse(Quickshell.env("R4U_THEME") || "{}"); } catch (e) { return {}; }
    }
    function c(key, fallback, alpha) {
        const v = Qt.lighter(root.t[key] || fallback, 1.0);  // string -> color
        return alpha === undefined ? v : Qt.rgba(v.r, v.g, v.b, alpha);
    }
    readonly property bool box: !!Quickshell.env("R4U_BOX")
    readonly property bool comic: !!Quickshell.env("R4U_COMIC")
    readonly property bool watch: !!Quickshell.env("R4U_WATCH")
    property var found: ({})  // monitor -> its paragraphs, once it was looked through
    readonly property bool ready: box || Quickshell.screens.every(s => found[s.name])
    readonly property bool empty: Object.values(found).every(p => !p.length)
    onReadyChanged: if (ready && comic && !reading) {
        const on = Object.keys(found).sort((a, b) => found[b].length - found[a].length)[0];
        if (on && found[on].length) read(on, 0, true);
    }
    property bool offline: false  // comics: the part that finds the bubbles is not here yet
    property bool drawing: false
    property int blind: 0  // monitors that could not be photographed
    onBlindChanged: if (blind >= Quickshell.screens.length) Qt.quit()
    property bool missed: false  // no text in the drawn box

    // reading: the paragraphs that are read, where their sentences are, and what is being said
    property string where: ""  // the monitor they are on
    property var chosen: []
    property var places: []
    property var st: ({})
    readonly property bool reading: st.speaking === true && chosen.length > 0
    readonly property var place: reading ? places[st.i] || null : null
    readonly property var word: place && typeof st.word === "number" ? place.words[st.word] || null : null

    function look(on, paras) { root.found = Object.assign({}, root.found, { [on]: paras }); }
    function start(on, shown, args) {
        reader.running = false;
        root.where = on; root.chosen = [shown]; root.places = []; root.missed = false; root.st = { speaking: true, loading: true, i: 0 };
        reader.command = ["r4u", "look"].concat(args);
        reader.running = true;
    }
    function shotOf(on) { return `${shot}/${on}.png`; }
    function read(on, hit, further) {
        start(on, found[on][hit], ["--read", shotOf(on), String(hit)].concat(further ? ["--on"] : []));
    }
    function readBox(on, x, y, w, h) {
        start(on, { x: x, y: y, w: w, h: h }, ["--read-box", shotOf(on)].concat([x, y, w, h].map(n => String(Math.round(n)))));
    }
    function r4u(cmd) { Quickshell.execDetached(["r4u", cmd]); }
    function toggle() { r4u(root.st.paused ? "resume" : "pause"); }

    Process {
        id: reader
        stdout: SplitParser {
            onRead: line => {
                try {
                    const got = JSON.parse(line);
                    if (!got.places) root.st = got;
                    else if (got.paras.length) { root.places = got.places; root.chosen = got.paras; }
                } catch (e) {}
            }
        }
        onExited: {
            if (running) return;  // another one was picked
            root.missed = root.places.length === 0;
            root.st = ({});
            if ((root.box || root.comic) && !root.missed) Qt.quit();
        }
    }
    Timer {  // left open and forgotten
        id: idle
        running: root.ready && (root.box || !root.empty) && !root.reading; interval: 30000
        onTriggered: Qt.quit()
    }

    Timer { running: root.ready && !root.box && root.empty && !root.reading && !root.drawing; interval: root.offline ? 9000 : 2500; onTriggered: Qt.quit() }

    Variants {  // a window on every monitor
        model: Quickshell.screens
        PanelWindow {
            id: win
            required property var modelData
            readonly property string name: modelData.name
            readonly property var paras: root.found[name] || []
            readonly property bool reading: root.reading && root.where === name
            screen: modelData
            visible: false  // until it is photographed, or it would be on the picture

            Process {
                running: true
                // twice the size: tesseract misses and misreads letters as small as a normal screen's
                command: ["grim", "-s", String(Math.max(2, win.modelData.devicePixelRatio)), "-o", win.name, root.shotOf(win.name)]
                onExited: code => {
                    if (code) { root.look(win.name, []); root.blind++; return; }
                    frost.source = "file://" + root.shotOf(win.name);
                    win.visible = true;
                    ocr.running = !root.box;
                }
            }
            Process {
                id: ocr
                command: ["r4u", "look", "--ocr", root.shotOf(win.name)]
                stdout: StdioCollector { id: seen }
                onExited: code => {
                    let paras = [];
                    root.offline = root.comic && code !== 0;
                    try { paras = JSON.parse(seen.text); } catch (e) {}
                    root.look(win.name, paras);
                }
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

            // the box being drawn, from where the button went down to the pointer
            property bool drawing: false
            onDrawingChanged: root.drawing = drawing
            property point a
            property point b
            readonly property rect sel: Qt.rect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(a.x - b.x), Math.abs(a.y - b.y))

            function find(mx, my) {  // the nearest paragraph; of two around the pointer the smaller one
                const x = mx * k, y = my * k;
                let best = -1, near = 24 * k, size = Infinity;
                for (let i = 0; i < win.paras.length; i++) {
                    const p = win.paras[i];
                    const d = Math.hypot(Math.max(p.x - x, 0, x - p.x - p.w), Math.max(p.y - y, 0, y - p.y - p.h));
                    if (d < near || (d === near && p.w * p.h < size)) { best = i; near = d; size = p.w * p.h; }
                }
                return best;
            }

            Item {
                anchors.fill: parent
                focus: true
                Keys.onEscapePressed: { if (root.reading) root.r4u("stop"); Qt.quit(); }
                Keys.onSpacePressed: if (root.reading) root.toggle()
                Keys.onRightPressed: if (root.reading) root.r4u("next")
                Keys.onLeftPressed: if (root.reading) root.r4u("back")

                // the screenshot, only seen through the glass (frosted while it rests in the corner)
                Image { id: frost; width: win.width; height: win.height }
                ShaderEffectSource {
                    id: under
                    sourceItem: frost
                    hideSource: true
                    sourceRect: Qt.rect(glass.x, glass.y, glass.width, glass.height)
                    width: glass.width; height: glass.height  // without a size there is nothing to blur
                    visible: false
                }

                Repeater {  // the sentence being read, line by line
                    model: win.reading && root.place ? root.place.lines : []
                    Rectangle {
                        required property var modelData
                        x: modelData[0] / win.k - 3; y: modelData[1] / win.k - 3
                        width: modelData[2] / win.k + 6; height: modelData[3] / win.k + 6
                        radius: Math.min(root.t.radius ?? 4, 4)
                        color: root.c("mark", "#ffd54a", 0.14)
                    }
                }
                Rectangle {  // the word
                    visible: win.reading && !!root.word
                    x: root.word ? root.word[0] / win.k - 3 : 0; y: root.word ? root.word[1] / win.k - 3 : 0
                    width: root.word ? root.word[2] / win.k + 6 : 0; height: root.word ? root.word[3] / win.k + 6 : 0
                    radius: Math.min(root.t.radius ?? 4, 4)
                    color: root.c("mark", "#ffd54a", 0.16)  // light enough to read the word through it
                    border { width: 2; color: root.c("mark", "#ffd54a") }
                    Behavior on x { NumberAnimation { duration: 70 } }
                    Behavior on width { NumberAnimation { duration: 70 } }
                }
                Rectangle {  // focus mode: everything but the line being read goes dark (one huge border with a hole)
                    id: dark
                    readonly property var hole: {
                        if (!win.reading || !root.place || !root.place.lines.length) return null;
                        const lines = root.place.lines, w = root.word;
                        const now = lines.filter(l => w && w[1] + w[3] / 2 >= l[1] && w[1] + w[3] / 2 <= l[1] + l[3]);
                        const show = now.length ? now : lines, last = show[show.length - 1];  // no word timing: the whole sentence
                        return [glass.p.x, show[0][1], glass.p.w, last[1] + last[3] - show[0][1]];
                    }
                    readonly property real size: Math.max(win.width, win.height)
                    visible: win.reading && root.t.focus === true && !!hole
                    x: hole ? hole[0] / win.k - 10 - size : 0; y: hole ? hole[1] / win.k - 8 - size : 0
                    width: (hole ? hole[2] / win.k + 20 : 0) + 2 * size; height: (hole ? hole[3] / win.k + 16 : 0) + 2 * size
                    radius: size + 6
                    color: "transparent"
                    border { width: size; color: Qt.rgba(0, 0, 0, 0.62) }
                }

                Rectangle {  // drawing a box: the rest of the screen goes a little darker
                    readonly property real size: Math.max(win.width, win.height)
                    visible: win.drawing || (root.box && !root.reading)
                    x: (win.drawing ? win.sel.x : 0) - size; y: (win.drawing ? win.sel.y : 0) - size
                    width: (win.drawing ? win.sel.width : 0) + 2 * size; height: (win.drawing ? win.sel.height : 0) + 2 * size
                    color: "transparent"
                    border { width: size; color: Qt.rgba(0, 0, 0, 0.35) }
                }
                Rectangle {
                    visible: win.drawing
                    x: win.sel.x; y: win.sel.y; width: win.sel.width; height: win.sel.height
                    color: "transparent"
                    border { width: 2; color: root.c("mark", "#ffd54a") }
                }

                Item {
                    id: glass
                    readonly property var p: win.reading ? root.chosen[root.place ? root.place.para : 0]
                        : win.hit >= 0 ? win.paras[win.hit] : null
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
                            running: !root.box && !root.found[win.name]; loops: Animation.Infinite
                            NumberAnimation { to: 0.35; duration: 600 } NumberAnimation { to: 1; duration: 600 }
                        }
                    }
                }

                Rectangle {  // a short hint next to the resting glass
                    visible: win.hit < 0 || root.reading
                    x: win.width - 86 - width; y: win.height - 50 - height / 2
                    width: hint.implicitWidth + 20; height: 30; radius: Math.min(root.t.radius ?? 15, 15)
                    color: root.c("card", "#000000", 0.72)
                    border.color: Qt.rgba(1, 1, 1, 0.12)
                    Text {
                        id: hint
                        anchors.centerIn: parent
                        color: root.c("text", "white")
                        font.family: root.t.font || "sans-serif"
                        text: root.reading && root.st.loading ? "Getting ready… · Esc stops"
                            : root.reading ? (root.st.paused ? "Paused · space goes on" : "Space pauses · ← → skip · Esc stops · right click closes")
                            : root.missed ? "No text in there · draw another box · Esc"
                            : root.watch ? "Draw a box where the game shows its text · Esc"
                            : root.box ? "Draw a box around the text · Esc"
                            : !root.found[win.name] && root.comic ? "Finding the speech bubbles…"
                            : !root.found[win.name] ? "Finding the text… or draw a box around it"
                            : win.paras.length ? "Click reads · shift+click reads on · drag draws a box · Esc"
                            : root.offline ? "The first comic needs the internet, to get what finds the bubbles"
                            : root.comic ? "No speech bubbles found here" : "No text found here"
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: root.box || win.drawing ? Qt.CrossCursor : win.hit >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onExited: if (!win.drawing) win.hit = -1  // the pointer went to another monitor
                    onPressed: mouse => { win.a = win.b = Qt.point(mouse.x, mouse.y); }
                    onPositionChanged: mouse => {
                        idle.restart();
                        if (pressedButtons & Qt.LeftButton) {
                            win.b = Qt.point(Math.max(0, Math.min(width, mouse.x)), Math.max(0, Math.min(height, mouse.y)));
                            if (Math.max(win.sel.width, win.sel.height) > 8) win.drawing = true;
                        }
                        win.hit = win.drawing ? -1 : win.find(mouse.x, mouse.y);
                    }
                    onReleased: mouse => {
                        if (mouse.button === Qt.RightButton) return Qt.quit();
                        if (win.drawing && root.watch) {
                            const s = win.screen;  // where the box is on the whole desktop
                            Quickshell.execDetached(["r4u", "watch", "--at"].concat(
                                [s.x + win.sel.x, s.y + win.sel.y, Math.max(16, win.sel.width), Math.max(16, win.sel.height)].map(n => String(Math.round(n)))));
                            return Qt.quit();
                        }
                        if (win.drawing) root.readBox(win.name, win.sel.x * win.k, win.sel.y * win.k, win.sel.width * win.k, win.sel.height * win.k);
                        else if (win.hit >= 0) root.read(win.name, win.hit, root.comic || !!(mouse.modifiers & Qt.ShiftModifier));
                        win.drawing = false;
                    }
                }
            }
        }
    }
}
