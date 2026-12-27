pragma Singleton
import QtQuick

QtObject {
    readonly property color ink: "#f5f7f9"
    readonly property color soft: "#b9ffffff"
    readonly property color faint: "#73ffffff"
    readonly property color fill: "#1fffffff"      // a control's body on glass
    readonly property color fillHover: "#33ffffff"
    readonly property color glass: "#7a14171b"     // the tint of dark glass
    readonly property color onAccent: "#0b1210"

    readonly property color mouse: "#7ee6bd"
    readonly property color swipe: "#8fc3ff"
    readonly property color hold: "#ffc979"
    readonly property color rest: "#e4e8ec"
    readonly property color bad: "#ff8f7d"

    // Inter in four weights, under a name of its own so that an Inter installed on the computer isn't mixed in.
    // TrueType, because Windows doesn't open web fonts (.woff2).
    readonly property string text: regular.status === FontLoader.Ready ? regular.name : "Segoe UI"
    property FontLoader regular: FontLoader { source: "../assets/fonts/Inter-Regular.ttf" }
    property FontLoader medium: FontLoader { source: "../assets/fonts/Inter-Medium.ttf" }
    property FontLoader semibold: FontLoader { source: "../assets/fonts/Inter-SemiBold.ttf" }
    property FontLoader bold: FontLoader { source: "../assets/fonts/Inter-Bold.ttf" }
    // IBM Plex Sans Arabic, for the letters that Inter doesn't have (see prepare in app.py)
    property FontLoader arabic: FontLoader { source: "../assets/fonts/PlexArabic-Regular.ttf" }
    property FontLoader arabicMedium: FontLoader { source: "../assets/fonts/PlexArabic-Medium.ttf" }
    property FontLoader arabicSemibold: FontLoader { source: "../assets/fonts/PlexArabic-SemiBold.ttf" }
    property FontLoader arabicBold: FontLoader { source: "../assets/fonts/PlexArabic-Bold.ttf" }

    // The accent of a mode; while a pose is held to leave it, the colour of waiting.
    function accent(mode, hold) {
        if (hold > 0) return Theme.hold
        return mode === "mouse" ? mouse : mode === "swipe" ? swipe : rest
    }
}
