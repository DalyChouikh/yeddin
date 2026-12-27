pragma Singleton
import QtQuick
import Yeddin

// Every text that is shown: Words.say("Start"), or with values, Words.say("Get %1", version). See language.py.
QtObject {
    readonly property bool rightToLeft: Translator.rightToLeft
    readonly property string language: Translator.language
    readonly property var codes: Translator.codes
    readonly property var names: Translator.names
    readonly property real line: language === "fr" ? 396 : 336   // the longest about a gesture, see HintRow.qml
    function say(text, ...values) { return Translator.translate(Translator.language, text, values) }
}
