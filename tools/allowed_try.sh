# What macOS does with "Screen Recording" and "Accessibility" when an app without Apple's signature is replaced by its next version.
ID=io.github.legomaster188.fntd-looter-2
DB="/Library/Application Support/com.apple.TCC/TCC.db"
APP=/Applications/Try.app
mkdir -p allowed
exec > allowed/what.txt 2>&1
sw_vers

make() {                                                # the app, as version $1
    rm -rf "$APP" && mkdir -p "$APP/Contents/MacOS"
    cat > try.swift <<SWIFT
import AppKit
import ApplicationServices
let version = "$1"
let ask = CommandLine.arguments.contains("ask")
var text = "version \(version): may look \(CGPreflightScreenCaptureAccess()), may click \(AXIsProcessTrusted())\n"
if ask {
    let got = CGRequestScreenCaptureAccess()
    let trusted = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
    text += "version \(version) has asked: \(got) \(trusted)\n"
}
try! text.write(toFile: "/tmp/said.txt", atomically: true, encoding: .utf8)
if ask { NSApplication.shared.setActivationPolicy(.regular); RunLoop.main.run(until: Date(timeIntervalSinceNow: 6)) }
SWIFT
    swiftc -o "$APP/Contents/MacOS/Try" try.swift
    cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>$ID</string><key>CFBundleExecutable</key><string>Try</string>
<key>CFBundleName</key><string>Try</string><key>CFBundlePackageType</key><string>APPL</string><key>CFBundleShortVersionString</key><string>$1</string></dict></plist>
PLIST
    codesign --force --deep --sign - "$APP"
    echo "made version $1:" $(codesign -d -r- "$APP" 2>&1 | grep designated)
}
switch_on() {                                           # as System Settings does it for the app that is there now
    codesign -d -r- "$APP" 2>&1 | sed -n 's/^.*designated => //p' > req.txt
    csreq -r req.txt -b req.bin
    for what in ScreenCapture Accessibility; do
        sudo sqlite3 "$DB" "INSERT OR REPLACE INTO access (service,client,client_type,auth_value,auth_reason,auth_version,csreq,indirect_object_identifier_type,indirect_object_identifier,flags) VALUES('kTCCService$what','$ID',0,2,4,1,X'$(xxd -p req.bin | tr -d '\n')',0,'UNUSED',0);"
    done
    sudo killall tccd; sleep 2
}
shown() { sudo sqlite3 "$DB" "SELECT service, auth_value FROM access WHERE client='$ID'" | tr '\n' ' '; echo "<- what System Settings shows (2 is on)"; }
run() { rm -f /tmp/said.txt; open -W "$APP" "$@"; cat /tmp/said.txt; }

make 1; switch_on; run; shown
echo "--- version 2 takes its place"
make 2; run; shown
echo "--- it asks as 2.2 does"
open "$APP" --args ask; sleep 4; screencapture -x allowed/asks_as_before.png; sleep 5; cat /tmp/said.txt; shown
echo "--- it drops the old entries first, without a password"
for what in ScreenCapture Accessibility; do /usr/bin/tccutil reset $what $ID; echo "exit $?"; done; shown
open "$APP" --args ask; sleep 4; screencapture -x allowed/asks_anew.png; sleep 5; cat /tmp/said.txt; shown
echo "--- switched on for version 2, and opened again"
switch_on; run; shown
