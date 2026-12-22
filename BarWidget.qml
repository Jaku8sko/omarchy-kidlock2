import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import qs.Ui

// Simple lock ON / OFF button for the Omarchy bar.
// State comes only from `kidlock status` (which reads Hyprland's submap).
BarWidget {
  id: root
  moduleName: "io.github.jaku8sko.kidlock"

  // Installed CLI location is fixed so the widget works even when the shell's
  // PATH lacks ~/.local/bin. Exposed as a property for offline visual tests.
  property string cliPath: Quickshell.env("HOME") + "/.local/bin/kidlock"
  property bool locked: false
  property bool reachable: true
  property bool actionFailed: false
  property bool refreshPending: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // BarIconButton handles its own orientation; keep the slot on vertical bars too.
  implicitWidth: root.vertical ? root.barSize : button.implicitWidth
  implicitHeight: button.implicitHeight

  function refresh() {
    if (statusProc.running) refreshPending = true
    else statusProc.running = true
  }

  function toggle() {
    if (toggleProc.running) return
    toggleProc.running = true
  }

  Process {
    id: statusProc
    command: [root.cliPath, "status", "--flat"]

    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var s = text.trim()
        if (s === "LOCKED" || s === "UNLOCKED") {
          root.locked = (s === "LOCKED")
          root.reachable = true
        } else {
          root.reachable = false
        }
      }
    }

    onExited: function(exitCode) {
      if (exitCode !== 0) root.reachable = false
      if (root.refreshPending) {
        root.refreshPending = false
        Qt.callLater(root.refresh)
      }
    }
  }

  Process {
    id: toggleProc
    command: [root.cliPath, "toggle"]

    onExited: function(exitCode) {
      if (exitCode === 0) {
        root.actionFailed = false
      } else {
        // Keep this visible (do not let the status poll erase it immediately).
        root.actionFailed = true
        if (root.bar) root.bar.run("omarchy-notification-send 'Keyboard lock' 'Lock toggle failed -- run kidlock doctor for the reason, then click to retry'")
      }
      // Refresh only after toggle finished: no race with an in-flight status.
      root.refresh()
    }
  }

  // Never let a stuck child process wedge the indicator forever.
  Timer {
    interval: 4000
    running: statusProc.running
    repeat: false
    onTriggered: {
      root.reachable = false
      statusProc.signal(15)
    }
  }

  Timer {
    interval: 8000
    running: toggleProc.running
    repeat: false
    onTriggered: {
      toggleProc.signal(15)
      root.refresh()
    }
  }

  // External CLI changes (terminal/SSH/systemd) are picked up within 1.5s;
  // clicks on this widget refresh immediately when toggle exits.
  Timer {
    interval: 1500
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar

    // Material Design Nerd Font glyphs (rendered in theme fg / urgent colour,
    // rather than colour emoji whose appearance varies by font).
    text: root.locked ? "\u{f033e}" : "\u{f033f}"
    active: root.locked
    useActiveColor: true
    dimmed: !root.reachable || toggleProc.running || root.actionFailed
    interactive: !toggleProc.running
    tooltipText: !root.reachable
      ? strings.t("tooltip.unavailable")
      : (toggleProc.running
        ? strings.t("tooltip.switching")
        : (root.actionFailed
          ? strings.t("tooltip.failed")
          : (root.locked
            ? strings.t("tooltip.on")
            : strings.t("tooltip.off"))))
    onPressed: function(b) {
      if (b === Qt.LeftButton) root.toggle()
    }
  }
}
