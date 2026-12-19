import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "elberte.panteao"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight
  property string mode: "off"
  property bool failed: false

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    running: true
    command: [Quickshell.env("HOME") + "/.local/bin/panteao-jogo", "init"]
    onExited: function(code) {
      root.failed = code !== 0
      status.reload()
    }
  }

  FileView {
    id: status
    path: Quickshell.env("XDG_RUNTIME_DIR") + "/panteao-jogo.state"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      const value = text().trim()
      if (["on", "off", "warning"].includes(value)) {
        if (root.mode !== value) root.failed = false
        root.mode = value
      }
    }
  }

  Process {
    id: change
    onExited: function(code) {
      root.failed = code !== 0
      status.reload()
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    active: root.mode !== "off"
    text: root.failed || root.mode === "warning" ? "󰢉" : root.mode === "on" ? "󰊴" : "󰊵"
    tooltipText: strings.t(root.failed ? "failed" : root.mode)
    onPressed: function(mouseButton) {
      if (mouseButton !== Qt.LeftButton || change.running) return
      change.command = [Quickshell.env("HOME") + "/.local/bin/panteao-jogo", root.mode === "off" ? "on" : "off"]
      change.running = true
    }
  }
}
