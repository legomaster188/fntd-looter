// A stand-in for Roblox, built and used by mac_check.py. It shows saved match pictures, tints the area round the
// cursor like a unit preview (red on the left half, green on the right), takes two units with three upgrades each,
// shows the next picture (less money) whenever something is bought, and writes down every key and click it gets.
// A unit takes a click anywhere on its body, which is as high as the preview was, and of two the one in front gets it.
// The preview is as large as the stand-in for Windows has it: it grows with the window.
//   RobloxPlayer <folder with 0.png, 1.png, ...> <log file> [full]
import Cocoa

let folder = CommandLine.arguments[1]
FileManager.default.createFile(atPath: CommandLine.arguments[2], contents: nil)
let journal = FileHandle(forWritingAtPath: CommandLine.arguments[2])!

func note(_ line: String) {
    journal.write((line + "\n").data(using: .utf8)!)
}

final class Game: NSView {
    var pictures: [NSImage] = []
    var shown = 0
    var holding = false
    var units: [(at: NSPoint, level: Int)] = []
    var chosen: Int?
    var mouse = NSPoint.zero

    var zoom: CGFloat { bounds.height / 720 }       // 1 in a window that is 720 high
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }

    override func draw(_ dirty: NSRect) {
        pictures[shown].draw(in: bounds, from: .zero, operation: .copy, fraction: 1, respectFlipped: true, hints: nil)
        if holding {
            (mouse.x < bounds.width / 2 ? NSColor.red : NSColor.green).withAlphaComponent(0.35).setFill()
            let r = 80 * zoom
            NSBezierPath(ovalIn: NSRect(x: mouse.x - r, y: mouse.y - r, width: 2 * r, height: 2 * r)).fill()
        }
    }

    func bought() { shown = min(shown + 1, pictures.count - 1) }

    override func mouseMoved(with event: NSEvent) {
        mouse = convert(event.locationInWindow, from: nil)
        needsDisplay = true
    }

    override func mouseDown(with event: NSEvent) {
        mouse = convert(event.locationInWindow, from: nil)
        note("click \(mouse.x / bounds.width) \(mouse.y / bounds.height)")
        if holding {
            if mouse.x < bounds.width / 2 {
                note("clicked on red")
            } else if units.count < 2 {
                units.append((mouse, 1))
                holding = false
                bought()
                note("placed")
            }
        } else {
            chosen = nil                             // its feet are where it was placed, and its head is where the preview ended
            for (i, unit) in units.enumerated() {
                let beside = 22 * zoom, above = 80 * zoom, below = 20 * zoom
                let onIt = abs(unit.at.x - mouse.x) <= beside && mouse.y >= unit.at.y - above && mouse.y <= unit.at.y + below
                if onIt && (chosen == nil || unit.at.y > units[chosen!].at.y) {
                    chosen = i
                }
            }
        }
        needsDisplay = true
    }

    override func keyDown(with event: NSEvent) {
        let held = event.modifierFlags.intersection([.command, .control, .option, .shift])
        note("key \(event.keyCode) \(held.rawValue)")
        switch event.keyCode {
        case 18: holding = true
        case 12: holding = false; chosen = nil
        case 14:
            if let i = chosen, units[i].level < 4 {
                units[i].level += 1
                bought()
                note("upgraded")
            }
        default: break
        }
        needsDisplay = true
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 960, height: 540),
                      styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
window.title = "Roblox"
window.acceptsMouseMovedEvents = true
window.collectionBehavior = [.fullScreenPrimary]
let game = Game(frame: NSRect(x: 0, y: 0, width: 960, height: 540))
var number = 0
while let picture = NSImage(contentsOfFile: "\(folder)/\(number).png") {
    game.pictures.append(picture)
    number += 1
}
window.contentView = game
window.makeFirstResponder(game)
if let screen = NSScreen.main {
    window.setFrameTopLeftPoint(NSPoint(x: screen.visibleFrame.minX + 20, y: screen.visibleFrame.maxY - 4))
}
window.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
if CommandLine.arguments.count > 3 {
    DispatchQueue.main.asyncAfter(deadline: .now() + 1) { window.toggleFullScreen(nil) }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
    note("open \(game.pictures.count) bar \(window.frame.height - game.frame.height) scale \(window.backingScaleFactor) size \(game.frame.width)x\(game.frame.height)")
}
app.run()
