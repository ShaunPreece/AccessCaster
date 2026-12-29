"""AccessCaster application version. SINGLE SOURCE OF TRUTH.

`__version__` is bumped by hand, for a release. It NEVER changes automatically
(not per build, not per commit). Everything that shows or stamps a version reads from
here so there is exactly one number to change:
  - the app:       the Help page's credit line (`native/help_section`), the update check
                   (`app_updates`) and the User-Agent of every web request (`web`).
  - the build:     ProjectBuilds/build_installer.ps1 reads it and names the installer
                   Output/AccessCasterSetup-v<version>.exe.
  - the installer: ProjectBuilds/installer.iss takes it as the /DAppVer define and sets
                   AppVersion + the output filename from it.
  - the release notes: ProjectBuilds/make_release_notes.py turns the newest HISTORY entry into
                   the page the installer shows once its files are in place, and the update
                   dialog reads the same text.

Format: SemVer, "MAJOR.MINOR.PATCH" with an optional pre-release label, e.g. "2.63.0" or
"2.64.0-beta.1". Three parts because the update scheme (`selfupdate/versions.py`) refuses anything
else, and a build whose own version it cannot read never checks for updates at all. A pre-release
label puts the build on the beta track. The UI says "version 2.63.0" in words: never "v2.63.0",
which a screen reader reads as "volt".

HISTORY IS DATA, NOT PROSE, and that is the whole point of it being a list rather than a paragraph.
The release notes are GENERATED from it, so there is no second copy to fall out of step: a
hand-written ReleaseNotes file beside this one diverges within two releases.

Write each entry for a USER, not for the project: what they can now do, what stopped going wrong,
and anything they must know about their own settings. Newest first.

A CORRECTION TO THE APP'S OWN HELP EARNS NO ENTRY. Release notes say
what CHANGED for the reader; a help page that now describes the app accurately is the help page
doing its job, and listing it tells them only that it used to be wrong. Same for a typo, a reworded
hint or a tidied label. If the fix came with a real change in what the app does, the entry is about
the change.
"""
from __future__ import annotations

__version__ = "3.6.0"

# (version, [(heading, body), ...]). Each entry is a heading and one paragraph in the release
# notes, in order.
HISTORY = [
    ("3.6.0", [
        ("Linked pairs in the output mixes",
         "A stereo-linked pair now has its own place in Output mixes, mix presets, the "
         "level check and auto gain. Before, Output mixes listed its two mics, and muting "
         'them there did nothing. If you applied "Chat = my mic only" with a pair linked, '
         "apply it again so that it covers the pair. The desk can't use a linked pair for "
         "voice effects or Back Channel, and the pad settings now say so. Thanks to Jose, "
         "who reported it."),
        ("RODE's ASIO driver works alongside AccessCaster",
         '"Warn when the main mix clips" has been removed. It listened to the desk all the '
         "time, which stopped RODE's ASIO driver from opening it. The level check still "
         "tells you when a channel clips. Thanks to Jose, who reported it."),
        ("Setup check",
         "A new page in Device, in place of Current state. It lists settings that are "
         "probably mistakes, such as a condenser mic with no phantom power, or a muted "
         "channel that can still be heard. Each one says what to do, and Enter takes you "
         "to the page that changes it. You can ignore any you meant to set. The desk's "
         "current state is still there, below the list."),
        ("Custom mixes keep their levels",
         "A level check or auto gain no longer wipes levels you set by hand in a Custom "
         "Chat mix. Mix presets and profiles no longer set the wrong level for a channel "
         "that isn't on a fader."),
        ("The status bar follows the pad bank",
         "It now changes as soon as you switch banks on the desk."),
    ]),
    ("3.5.1", [
        ("Your own mic presets hold the whole chain",
         "Save as preset now records every processing setting on the channel: the EQ frequencies "
         "and widths, the high-pass filter, and the compressor, gate and de-esser timings as well "
         "as their levels. Before, it kept only the levels, so applying your preset to another mic "
         "left the rest as that mic had it. Pan is still left where it is. Presets you saved "
         "before this update are missing those settings, so save them again. Thanks to Neal, who "
         "reported it."),
        ("Changes made in RODE's app are announced accurately",
         "Adding a source to a Custom mix from RODE's app is now announced as just that. Before, "
         "it could also name a USB 2 change and a fader moving, neither of which happened."),
    ]),
    ("3.5.0", [
        ("Updates are asked in the window",
         "AccessCaster now looks for a new version once as it starts. If it finds one, it asks you "
         "in its window: straight away if the window is open, otherwise the next time you open it. "
         "It no longer raises Windows notifications, which were gone before a screen reader could "
         "reach them. The Updates page's how-often choice is now Check for updates when "
         "AccessCaster starts, on by default; if yours was only when I ask, it stays off. The "
         "desk's firmware check follows the same setting. The first start after an update says "
         "which version you are now on."),
        ("Restore the setup only",
         "A backup or profile can restore just the setup: the fader layout, fader levels and "
         "channels. It leaves the monitor level, output section, MIDI, the desk's own settings and "
         "the USB mode alone, so the desk's USB audio is not interrupted. Choose Restore setup only "
         "on the Backups page. Thanks to Sander, who built it."),
        ("A check after every restore",
         "After a profile restore, AccessCaster reads the desk back. It tells you that every "
         "setting matches, or names the ones that differ, using the names the pages use."),
        ("Custom sub-mixes as the desk has them",
         "On a Custom output, each source has the desk's three states: muted, linked to its main "
         "fader with a level of its own on top, or unlinked. Before, a linked source with a level "
         "of its own was read as unlinked, and a mix preset holding one unlinked it. Thanks to "
         "Amethyst, who built it."),
        ("Your own channel names",
         "A channel can take a name of your own, set on its Channel settings tab. Names are kept "
         "for each desk, go with your app settings export, and are saved in profiles. "
         "Announcements say both names unless Announce only my own names for channels is on."),
        ("Linked pairs move between faders",
         "A stereo-linked pair is offered in every fader's list and moves like any channel, taking "
         "its processing with it. Thanks to Jose, who asked for it."),
        ("Outputs say output",
         "The five outputs that share a name with a channel are now Bluetooth output, USB 1 "
         "output, Chat output, USB 2 output and CallMe 1 output."),
        ("Voice effect and ducking pads",
         "A voice effect pad's settings choose its mic, and whether it latches or is momentary. A "
         "Ducking pad's settings set the ducking depth, from 3 to 90 dB. Profiles save all three."),
        ("Fader levels in decibels",
         "Channel levels follow Speak slider values as: decibels, percent or both. This covers "
         "fader moves, the encoder, mix levels and the sliders, and 0 dB is said as unity."),
        ("Backups keep to their own copy",
         "A backup could be matched to another backup's copy on a new or erased drive, and "
         "deleting it then deleted that copy. Each backup now pairs only with the copy it made."),
    ]),
    ("3.4.1", [
        ("The encoder no longer goes dead",
         "If the encoder stopped moving anything, AccessCaster puts it back on the virtual faders "
         "and the monitor level. Before, this was skipped whenever any of those levels sat at 0 or "
         "full, so the encoder could stay dead. It is also put back when the desk connects."),
        ("Turning the encoder against a stop",
         "At 0 or full the desk says nothing when you keep turning, so a working encoder sounded "
         "dead. AccessCaster now says which level the encoder is on and where it sits, once per "
         "turn."),
        ("A second computer on USB 2",
         "With only the desk's USB 2 socket connected to this computer, AccessCaster now says the "
         "desk is connected for audio only, in the window title, at start-up and on the Device "
         "page. Before, it said no desk was connected, or called it a fault."),
        ("Older desk firmware",
         "On firmware older than AccessCaster has been tested with, a routing read that fails now "
         "says it is the firmware, not that a phone caller is connected, and the firmware warning "
         "says how to update the desk."),
        ("Output mixes keep following their faders",
         "A source whose fader sat at the bottom, or one step above it, could be saved in a mix "
         "scheme or profile as a fixed level, and restoring it then stopped that source following "
         "its fader in that output. It now stays linked. Thanks to Sander, who found and fixed "
         "it."),
    ]),

    ("3.4.0", [
        ("Linked stereo pairs have their own channel",
         "When you link two mics into a stereo pair on the Faders page, the pair now has its own "
         "page under Channels and Processing in place of the two mics, with its gain, phantom "
         "power, mic type, processing, effects and left and right pan. Before, a linked pair had no "
         "page, and changing the two mics did nothing while they were linked. A pair linked for "
         "the first time starts with the first mic's processing and mic settings, so linking no "
         "longer changes how it sounds. Auto gain and the level check are not offered on a pair. "
         "Thanks to Jose, who reported it."),
        ("Restoring a profile or backup",
         "Restoring now puts back the USB input mode before the faders, so a profile saved in "
         "Expanded brings Game, Music, A and B back onto their faders. Empty faders and linked mic "
         "pairs now come back too, and each channel keeps its processing when a restore moves it. "
         "Anything a restore cannot put back is named in its result instead of being skipped "
         "silently."),
    ]),

    ("3.3.1", [
        ("Up and Down arrows on sliders in JAWS",
         "In JAWS, Up and Down arrow on a slider said the value from before the key, so each press "
         "seemed a step behind and arrowing back never landed where you started. Each press now "
         "says the new value, as Left and Right arrow always did. The slider itself always moved "
         "one step at a time."),
    ]),

    ("3.3.0", [
        ("Sliders in JAWS",
         "Every slider now speaks its value in words, such as -20 decibels, in JAWS as well as "
         "NVDA. Before, JAWS said a percent, and on a display scaled above 100 percent some "
         "sliders were silent as you moved them. Up arrow and Page Up now raise a slider, as Right "
         "arrow does. AccessCaster no longer repeats a value after you move a slider, since your "
         "screen reader has already read it."),

        ("Speak slider values as",
         "A new choice on App settings, Announcements: hear a slider's real value, its percent "
         "along the slider, or both, in either order. It covers every slider with a unit, such as "
         "a channel's level, the processing controls, a pad's volume and the output delay, and "
         "gain changes made on the desk."),

        ("Sharper on scaled displays",
         "On a display scaled above 100 percent, the window is drawn at full resolution instead "
         "of stretched."),
    ]),

    ("3.2.0", [
        ("Processing in real units",
         "The EQ, high-pass filter, compressor, noise gate, de-esser and Aphex controls now show "
         "and speak real values, such as -20 decibels, 3 to 1, 1.68 kilohertz or 21 "
         "milliseconds, instead of percent. The noise gate's range is still a percent."),

        ("Auto gain and level check sounds",
         "Their start, stop and clipping sounds now play where the announcer speaks, so they are "
         "heard even when Windows' default output is somewhere else."),

        ("A backup for each desk, and an automatic firmware check",
         "Each desk you connect is offered its own as-found backup, even a second desk plugged in "
         "later. AccessCaster checks for new desk firmware on its own update schedule and shows "
         "one Windows notification per desk; choosing it opens the install question."),

        ("Fixes",
         "Solos, mutes and fader levels are read from each fader's own settings, so a stray "
         "setting on the desk cannot shift them. Lists no longer read themselves out again when "
         "the desk updates them. The SMART pads no longer offer a processing shortcut that did "
         "nothing. Monitor mixes no longer say they are unavailable during a phone call, because "
         "they work."),
    ]),
    ("3.1.1", [
        ("Updating no longer gets stuck",
         "Installing an update could stop with Setup saying it was unable to close all "
         "applications. AccessCaster now closes as soon as Setup asks, and Setup closes a copy "
         "that does not, then starts AccessCaster again as before."),

        ("Open AccessCaster brings the window to the front",
         "The Open AccessCaster shortcut sometimes said to use Alt+Tab, when the window was in "
         "fact coming to the front. It now waits for Windows to finish bringing it forward."),

        ("Fader names read from each fader alone",
         "AccessCaster now reads each fader's channel from that fader alone, so a stray setting "
         "elsewhere on the desk cannot shift every fader's name along by one."),

        ("Copying sounds to the SMART pads",
         "Copying a sound to a pad, or saving a backup with its pads, could stop with \"did not "
         "mount\" on some computers even though the desk's pad storage had appeared. AccessCaster "
         "now waits longer before asking the desk to try again, and accepts pad storage that holds "
         "no pads yet. If it still cannot use the storage, the message says what it found, such "
         "as security software blocking removable drives."),

        ("A warning when the desk's firmware is older than any tested",
         "If your desk's firmware is older than 1.7.3, the oldest AccessCaster has been tested on, "
         "the status bar summary and the Device page's Firmware line say so, because some settings "
         "may not read or take until it is updated."),
    ]),
    ("3.0.0", [
        ("AccessCaster has its own window",
         "AccessCaster 3 is a Windows app. The web page is replaced by a Windows window: a tree of categories on the left and the "
         "chosen page on the right. F6 moves between them, Alt and 1 to 9 jump to a category, and "
         "Ctrl and Tab move between pages, or between tabs on a page with tabs. F5 reads the "
         "category from the desk again. Remote access has gone with the web page, so nothing "
         "outside this computer can reach AccessCaster, and it no longer needs a firewall rule. "
         "Installing over an earlier version offers to remove the one it added."),

        ("Closing the window keeps AccessCaster running",
         "Your shortcuts and announcements keep working from the notification area, and opening "
         "AccessCaster again brings the window back where you left it. To have closing the window "
         "quit instead, turn off Keep running in the system tray on the App settings General page. "
         "If the desk is part-way through something, such as a restore, Quit tells you and waits."),

        ("AccessCaster tells you when there is a new version",
         "Once a day, or as often as you choose, AccessCaster checks for a newer version and shows a "
         "Windows notification if there is one. Nothing is installed until you choose. Press F12 in "
         "the window, or use the tray menu, to hear what changed, then choose Install now, Skip "
         "this version or Later. Installing closes AccessCaster for a moment, then starts it again "
         "on the new version and tells you so. It only contacts updates.slightperception.com, and "
         "refuses any version that is not signed as ours."),

        ("App settings, on Alt plus 8",
         "Everything about AccessCaster itself, rather than the desk, is in one place: "
         "announcements, keyboard shortcuts, starting at sign-in, saving these settings to a file, "
         "and updates. Help moves to Alt plus 9."),

        ("Install the desk's firmware updates",
         "When RODE has a new firmware version, the Device page's Hardware section offers to "
         "install it. AccessCaster backs the desk up first, then lets the desk download and install "
         "the update and restart, and tells you the version it comes back on. It takes about five "
         "minutes, and the desk's setup screens may then need someone sighted."),

        ("Wifi: scan, join and disconnect",
         "Scan for networks lists what the desk can see, and choosing one asks only for its "
         "password. Disconnect leaves the network the desk is on; joining it again needs the "
         "password."),

        ("The desk's state in the status bar",
         "The spoken summary at start-up is replaced by the window's status bar, which lists only "
         "what needs your attention, such as a mute, a pad left on or a card nearly full. Read it "
         "with NVDA and End, Insert and Page Down in JAWS, or Narrator and backslash."),

        ("One clip warning",
         "The level warnings are replaced by one switch on the Announcements page, Warn when the "
         "main mix clips, which says Main mix clipping when the main mix reaches full scale."),

        ("Holding the encoder mutes what it controls",
         "A long press of the encoder mutes the channel or monitor it is on, including a channel "
         "chosen with its channel button, and the announcer says so."),

        ("Announcements start sooner",
         "A moving fader's levels are heard while it moves, not only where it stops. Restoring a "
         "backup no longer reads out every level it puts back. Recording's sound can be speech, a "
         "tone or nothing."),

        ("SMART pads: restore only the pads",
         "Pad maintenance can put back just the pads from a backup, leaving every other setting "
         "alone. A factory reset now keeps a backup of the factory pads, so they can come back "
         "later."),

        ("Auto gain and the level check are quicker",
         "Auto gain says each instruction before its start tone, and each take is 15 seconds "
         "instead of 30. The level check starts and stops without a delay, and says quiet when the "
         "channel goes quiet."),

        ("Troubleshooting in the help",
         "A new help topic answers questions such as my desk has stopped responding, I can't hear a "
         "channel, and my screen reader has gone silent."),

        ("Changes made elsewhere are spoken",
         "When something changes on the desk's touchscreen or in RODE's app, AccessCaster says what "
         "changed, in one sentence. While RODE's app is open, it saves them up and says them when "
         "you come back to AccessCaster or close RODE's app."),

        ("The window keeps up with the desk",
         "Pages update by themselves when something changes on the desk, so you no longer need F5 "
         "to see it."),

        ("Using RODE's app at the same time",
         "AccessCaster tells you when RODE's app opens, and keeps up with what it changes. A new "
         "help topic in Troubleshooting explains how the two work together."),

        ("When no desk is connected",
         "The window's title says no desk connected, and pages that need a desk tell you why they "
         "are empty instead of showing controls that cannot work."),

        ("Bank shortcuts skip empty banks",
         "The bank keys step only through banks with pads on them, and never into the system bank."),

        ("A failed shortcut is heard with announcements off",
         "It plays the failed sound, so you know it did nothing."),

        ("The clip warning comes back after an audio drop",
         "If Windows loses the desk's audio for a moment, Warn when the main mix clips starts working "
         "again on its own."),

        ("Wifi scanning on firmware 1.7.7",
         "Scan for networks lists what the desk can see, instead of sometimes saying there are none."),

        ("Unit is now desk",
         "Everything AccessCaster shows and says calls it the desk. Your saved settings and shortcuts "
         "are unchanged."),
    ]),
    ("2.62", [
        ("CallMe: take guests' calls without the touchscreen",
         "RODE's CallMe lets a guest join your show from another RODECaster or from a web browser, "
         "over the unit's own internet connection, and until now every part of it was on the "
         "touchscreen. It has its own page now, CallMe, on Alt plus 5. Switch on Accept incoming "
         "calls and the page gives you the unit's code, which another RODECaster dials, and a guest "
         "link with a copy button, which anyone else opens in a browser. When someone calls, you "
         "hear who it is wherever you are, followed by a ringtone until you answer or it stops "
         "ringing, and Answer takes the call. The second button is Decline while a call is ringing "
         "and Hang up once you are talking, and the details of a connected call, how long it has "
         "been going, how fast the sound is arriving and how much is lost, are listed below them. "
         "You can also call another RODECaster by typing its code. The page shows your plan and "
         "the minutes left. The ringtone plays wherever announcements play, and Ring for incoming "
         "calls turns it off."),

        ("CallMe tells you when calls cannot work",
         "A guest's call never reaches the unit while it is offline or while CallMe 1 is on no "
         "fader, and neither the unit nor the guest is told why. While either is the case, the "
         "CallMe page shows only what is wrong, with the fix beside it: a link to the wifi "
         "settings, or a list of faders to put CallMe 1 on, each saying what it carries now. The "
         "full page comes back as soon as both are fixed."),

        ("Answer, hang up and extend from any program",
         "Control, Alt and Shift with C answers a call, and with D declines a ringing call or hangs "
         "up the one you are on, from any program. A new install has them already. If you have set "
         "up your own shortcuts, add them on the Device page under Keyboard shortcuts, from the "
         "CallMe kind."),

        ("Extend a call past the hour",
         "A call on RODE's free and standard plans ends after an hour unless it is extended. "
         "AccessCaster tells you five minutes before, and then Extend the call on the CallMe page "
         "gives it another hour, and so does the answer shortcut when nothing is ringing. Switch "
         "on Extend calls automatically and AccessCaster does it for you at the five-minute "
         "warning."),

        ("CallMe contacts",
         "Give a CallMe code a name and it becomes a contact, with its own Call, Edit and Delete "
         "buttons. Each contact can have its own keyboard shortcut, and a call to a contact is "
         "spoken by name. If a contact's code has changed, which happens when they switch incoming "
         "calls off and on, the app says so. Contacts are saved with the app's own settings, so "
         "they travel with a settings export."),

        ("The caller is a channel like any other",
         "CallMe 1 has its own Level, mute and processing on the Channels page while it is on a "
         "fader, and on a RODECaster Pro II its own row in the output mixes on the Routing page, "
         "so a caller's voice can be kept out of a headphone mix or the recording."),

        ("Four more inputs from this computer, each on its own fader",
         "Normally your computer looks to the unit like one stereo input, so everything Windows "
         "plays arrives on a single channel already mixed together. RODE's Expanded mode splits it "
         "into four separate inputs instead, named Game, Music, A and B, and AccessCaster can now "
         "switch it on and put each of them on a fader. Music, a call, a game and your screen "
         "reader then arrive as four channels rather than one, so you can fade or mute any of them "
         "on its own, keep one out of what a caller hears, or record them apart. It is on the "
         "Routing page under Master Mix, as \"What this computer sends\". One thing to know, and "
         "it is the unit's own rule rather than ours: each of the four appears in Windows only "
         "while that channel is sitting on a fader, so turning Expanded on is half the job. "
         "Switching back to Standard takes the four off their faders, as the unit's own screen "
         "does, with their processing kept for when you switch back."),

        ("Why your sound moves for a few seconds",
         "RODE's Virtual Devices driver fails to connect if anything is playing through the unit's "
         "Main output when Expanded comes on, your screen reader included. So while the unit "
         "reconnects, AccessCaster moves Windows' sound to another output, such as your "
         "computer's own speakers, for a few seconds, then on to System (RODECaster) once the "
         "driver has connected."),

        ("Nine separate inputs for recording and streaming",
         "Expanded together with \"Every channel, post-fader\" gives this computer nine separate "
         "inputs: your microphones, the pads, the call channels and the four from this computer, "
         "each its own device in Windows and pickable in anything that lets you choose a "
         "microphone. That is the setup for recording everything apart and fixing the balance "
         "afterwards, rather than having to get it right on the night."),

        ("AccessCaster can fetch RODE's driver for you",
         "Expanded needs RODE's Virtual Devices driver on this computer. If it is missing, a button "
         "appears on the Routing page that downloads RODE's own file, checks it really is signed "
         "by RODE, and runs their installer, which asks Windows for permission in the usual way. "
         "There is a second button beside it that just opens RODE's software page if you would "
         "rather do it by hand, and that one stays once the driver is in, because it is also how "
         "you repair or reinstall it. This download is the only thing AccessCaster does that "
         "connects to the internet, and it only ever happens when you press that button: never "
         "when the app starts, never on a timer, and never to check for a newer version."),

        ("The output mixes cover the new inputs, and so do your mix presets",
         "Game, Music, A and B are sources in the routing matrix and the monitor mix like any "
         "other, so you can include or exclude them per output and set how loud each one is in your "
         "own headphones. Mix presets save and restore them too, whichever mode the unit happened "
         "to be in when you saved. \"Chat = my mic only\" leaves them out as well, which matters "
         "more than it sounds: in Expanded your screen reader arrives on one of those four, so "
         "without this it would go down the line to a caller."),

        ("Dropdowns apply on Enter",
         "Every dropdown that changes the unit now works the same way: arrowing through it only "
         "browses, Enter applies the choice you are on, and moving away without Enter puts it back "
         "and says so. The Apply buttons beside the fader, output mix, headphone, USB, recording, "
         "mic type and mic preset dropdowns are gone, and the pad and Unit settings dropdowns no "
         "longer change anything just because you paused on an option. With a mouse, picking an "
         "option applies it straight away. The mic preset list now shows the preset the channel is "
         "on, and deleting a preset has its own dialog."),

        ("A simpler Keyboard shortcuts tab",
         "Your shortcuts are now one list. Arrow through it, press Enter to change a shortcut's "
         "key, Delete to delete it, or the Applications key for a menu that also turns it off or "
         "silences it. Every shortcut is held on the same keys, Control, Alt and Shift unless you "
         "change them with Change the keys to hold, so adding a shortcut only asks what it does "
         "and which key. Use the SMART pad keys adds or removes the pad keys as a set, and Restore "
         "default shortcuts puts the list back as a new install has it."),

        ("The page shortcuts moved up by one",
         "CallMe took Alt plus 5, so Backups is now Alt plus 6, Device Alt plus 7, and Help and "
         "About Alt plus 8."),

        ("Pan on stereo channels",
         "Pan on a stereo channel, such as USB, Chat, Bluetooth or CallMe, did nothing, because the "
         "unit pans those differently. A stereo channel now has two sliders, one for where each "
         "side sits, and a switch that links them into a single Pan control. A mic keeps its one "
         "Pan slider, which now says left or right as you move it."),

        ("Turning announcements off now silences all of them",
         "About half the app's speech did not come from the announcer's own reading of the unit, so "
         "switching announcements off left those still talking: a USB mode change would speak to "
         "you with announcements turned off. The switch is now enforced in the one place every "
         "spoken phrase passes through, so off means off."),

        ("Announcements can stay off after a restart",
         "Announcements now always come back on when AccessCaster starts, so it never opens in "
         "silence. If you would rather they stayed off, tick Start with announcements the way I "
         "left them, on the Announcements tab, and the app starts the way you left it, "
         "whether you switched them from the page, the tray or the keyboard shortcut. If you had "
         "already switched them off from the tray, that is kept and the box comes ticked."),

        ("Announcements speak while a recording is paused",
         "If announcements are switched off while recording, they now speak while the recording is "
         "paused, since nothing is being recorded, starting with Recording paused. They go quiet "
         "again when it resumes. Resuming from the app or the shortcut says Resuming and waits "
         "until it has finished, so the word does not end up in the recording."),

        ("A Back Channel pad no longer narrates what you just asked for",
         "One press of a mixer pad moves four channel states at once, both members' mute and their "
         "listen, and a momentary pad brings a second burst when you let go. The announcer spoke "
         "all eight, so a two second talkback push became eight announcements describing the state "
         "you had just chosen. A mixer pad now quietens the mute and listen lines for a moment "
         "around its own press. Censor and Ducking pads get it too."),

        ("The pad editor had Momentary and Latching the wrong way round",
         "Choosing Latching for a mixer pad set it to Momentary and the other way about, so a pad "
         "you set up in the app behaved as the opposite when you pressed it. If you have a mixer "
         "pad that never felt right, set its trigger mode again."),

        ("Eject and erase the card or drive",
         "The Recording page has a new section, The card and drive. Eject one before you pull it "
         "out, and reconnect it from the same button without unplugging it. Erase deletes "
         "everything on it, after asking you first. The unit's own storage, where your pad sounds "
         "live, is never offered. With no recordings on the unit the delete controls are hidden, "
         "and with no card or drive in, the section is a single line, so there is less to tab "
         "past."),

        ("Find out when there is new firmware",
         "The Device page, under Hardware, can ask RODE whether there is newer firmware for your "
         "unit, and tells you plainly when you already have the latest. The summary at start-up "
         "says so when there is an update. Installing it is still done on the unit's screen or "
         "with RODE's app, because an update restarts the unit and your computer's sound may be "
         "going through it."),

        ("Wifi says when it has connected",
         "Switching the unit's wifi on now waits until it has joined your network and says so, "
         "rather than leaving you to check back. With wifi off, its settings show only the switch. "
         "The Current state report on the Device page now includes the unit's network, and the "
         "summary spoken at start-up says when the unit is offline while incoming calls are on."),

        ("Your wifi password stays out of the log",
         "The diagnostic log records what the app sends to the unit, and that included your wifi "
         "password when you joined a network. Passwords are now left out, so the log is safe to "
         "send to somebody."),

        ("Restoring a backup is quicker with voice effect pads",
         "A restore no longer rebuilds voice effect pads that already match the backup, which "
         "saves about a minute and a half on a unit with the factory pads."),

        ("The page notices when the app restarts",
         "If AccessCaster stops while its window is open, the window now tells you, and says when "
         "it is back. After an update the window reloads itself, so you are never left using the "
         "old page with the new app."),

        ("Daylight saving is off the Device page",
         "The unit stores the setting but only its own touchscreen ever applies it, so the switch "
         "here did nothing. It still comes back with a backup."),
    ]),

    ("2.53", [
        ("The routing screen works again after the unit's 1.7.6 update",
         "RODE's firmware 1.7.6 broke the Routing page. It stopped showing your mix and said the "
         "matrix had changed shape, as though a caller were connected, and the fader levels lost "
         "their reference points with it. Nothing was actually wrong with your unit or your "
         "settings. AccessCaster was counting the unit's cross-points in a way that also swept up a "
         "second, unrelated grid belonging to RODECaster Sync, and 1.7.6 made that grid bigger to "
         "support the RODECaster Video. AccessCaster now counts only the grid it means, so the page "
         "reads correctly and will not be thrown by RODE adding another Sync device later. This "
         "affects the Duo the same way, so take this update before you take 1.7.6."),
    ]),

    ("2.52", [
        ("AccessCaster is public",
         "AccessCaster version 2.52 released to public. Thanks to Michael Babcock and Steven Scott "
         "for testing and feedback."),

        ("The headphone knobs tell you where they are",
         "The headphone level knobs on the unit have no notch or marker, so there is no way to tell "
         "by touch how far up one is set. AccessCaster now reads the level out as you turn one, the "
         "same way it does a fader. It follows your level announcement setting, so if you have "
         "those switched off the knobs stay quiet too."),

        ("One Backups page, and one list instead of two",
         "The Profiles page is now the Backups page, and it has one list instead of two. Before, "
         "your own saved profiles and the unit's own backups sat in separate sections with separate "
         "buttons, and nothing told you which of them would actually put your desk back. Now one "
         "button backs the unit up and one list holds everything you can restore from. Underneath, "
         "the unit keeps its own complete copy on its card or drive whenever there is one, and this "
         "computer always keeps a copy of your settings and pads, so a backup survives the drive "
         "being pulled, erased or filled. Restoring uses this computer's copy, for the reason in "
         "the next note."),

        ("Restoring no longer asks the unit to load its own backup",
         "The unit can crash when it restores its own copy of a backup. I measured it over a full "
         "day on my own Pro 2, with the app recording every command it sent: restoring the unit's "
         "own copy crashed it five times in thirty-one attempts, across three different backups. "
         "Restoring from this computer's copy did not fail once in nine. When it crashes, audio "
         "stops, every control stops answering, "
         "and unplugging the USB cable is not enough - the power lead has to come out, because the "
         "unit itself has stopped rather than the connection. If your screen reader plays through "
         "the RODECaster, you lose your speech until it is back, which is why this was worth "
         "changing rather than warning about. So the Restore button now always uses this "
         "computer's copy. It takes about two minutes instead of a few seconds and restores a "
         "little less. Backing up has not changed: the unit still makes its own copy alongside, "
         "because backing up has never caused this. Everything points to the unit rather than "
         "anything the app does wrong, though so far that is one desk on one computer, so I am not "
         "claiming it as settled. I am still working on it; if a safe way is found, the faster "
         "route will come back. Two places can still reach it, and you have to choose them "
         "deliberately: resetting the unit to factory settings, and restoring a backup the unit "
         "made on its own with no copy on this computer beside it. The dialog tells you when that "
         "is the case."),

        ("Backups the unit made itself are in the same list",
         "Backups made on the unit itself, at its touchscreen or in RODE's software, appear in the "
         "same list marked as made on the unit. They cannot be renamed, because the unit names its "
         "own and offers no way to change that. There is no copy of one on this computer, so "
         "restoring it has to ask the unit to load it - the one case that can still crash it, and "
         "the dialog says so before you press anything."),

        ("Deleting a backup clears it from the unit too",
         "Deleting a backup now removes both copies, this computer's and the unit's, so you are no "
         "longer left with a large file on the drive you believed you had deleted. The as-found "
         "backup still asks twice before it goes, since it is the only record of how your desk was "
         "before this app touched it."),

        ("Nothing you have saved needs converting",
         "Everything you have already saved is still there and still works. Your profiles appear in "
         "the new list without anything needing to be converted or saved again."),

        ("Mix presets now say which outputs they change",
         "A mix preset, on the Routing page, remembers where every sound is going: which sources "
         "each output carries, whether each one follows its fader, and the level of any you have "
         "set by hand. Applying one puts those mixes back in a single "
         "press. The problem was that some presets rewrite every output on the desk and others "
         "touch a single one, and nothing in the list told you which you were about to press. Now "
         "every preset ends with its answer. \"Every output\" means the whole desk goes back to "
         "what that preset holds, including any mix you have set by hand somewhere else. A named "
         "output, such as \"Chat only\", means that one mix changes and nothing else is "
         "touched. Thanks to Michael Babcock, who reported that there was no way to tell them "
         "apart."),

        ("You can save a preset for one output on its own",
         "Until now, saving a preset always captured the whole desk. There is a second save "
         "button on the Routing page which saves just the output you have chosen at the top of the "
         "tab, and its label names that output so you can hear what it will do before you press "
         "it. A single-output preset is the only kind that cannot disturb a mix you are currently "
         "listening to, which makes it the one worth putting on a keyboard shortcut for use "
         "mid-show. Presets you saved before this still cover every output, because that is what "
         "they have always done, and they now say so in the list."),

        ("A log of what the app has done",
         "The tray menu has a Diagnostic log entry. It opens a plain text record of what "
         "AccessCaster has sent to the unit and what came back. You do not need it day to day; it "
         "is there for when something goes wrong and you want to say what actually happened rather "
         "than describe it from memory."),
    ]),
    ("2.51", [
        ("The app is one word now: AccessCaster",
         "The app is now called AccessCaster, one word, wherever its name appears: the Start Menu, "
         "Installed apps, the window, and its own pages. Nothing you have saved is affected - your "
         "profiles, presets, keyboard shortcuts and settings are all kept where they always were and "
         "are not touched. If you had it set to start when you sign in, that still works, and this "
         "version tidies away the startup entry the old name left behind so it cannot start twice."),

        ("Build a mix minus by hand, without the touchscreen",
         "Custom routing now offers the source that matches the output you are configuring: USB 2 "
         "in the USB 2 mix, Chat in Chat, and so on. That switch was hidden, which made it "
         "impossible to build a mix minus by hand in the app - you had to use the unit's "
         "touchscreen. Untick it to take a computer's own audio back out of the feed that returns "
         "to it, so a second machine is audible in your headphones without hearing itself. Thanks to "
         "Michael Babcock, who found this and reported it in enough detail to fix it the same day."),

        ("It tells you the state of the desk when it opens",
         "The app opens on Channels and Processing rather than the Device page, and tells you the "
         "desk's state out loud instead: anything muted or soloed, a voice-effect pad left switched "
         "on, a recording already running, a drive nearly full, an output off its usual mix, and "
         "which SMART pad bank you are on. On a clean desk it is one sentence. There is a switch "
         "for it under Device, Announcements."),

        ("Mute can be a tone instead of a sentence",
         "Mute can play a tone instead of being spoken, for anyone who finds a sentence arrives too "
         "late: two notes falling for muted, two rising for unmuted. It is off by default and lives "
         "beside the other announcement settings. Thanks to Steven Scott, whose idea it was."),

        ("The window says which build you are running",
         "The window opens on a heading that names the app and its version, so you can always hear "
         "which build you are running, with the connected desk announced underneath it."),

        ("It names the right USB socket when it cannot find the unit",
         "If the app cannot find your unit it now tells you which socket the cable belongs in: the "
         "one nearest the power inlet. The other USB socket carries audio only, and a cable there "
         "looks connected while nothing can be controlled. The same is true after a factory reset, "
         "which occasionally leaves the unit off the USB connection until you unplug that cable and "
         "plug it back in; the reset warning and the Help page now say so, with RØDE's own recovery "
         "procedure if a replug is not enough."),

        ("Two things about your own settings",
         "Two things worth knowing about your own settings. Units are now identified by their USB "
         "serial number, which does not change, rather than by a value that turned out to move when "
         "the unit is reset - so the app no longer loses track of which desk it is talking to. If "
         "you had mic presets showing as applied, that record starts fresh. And Help has a new "
         "section on what to do if the unit stops responding."),
    ]),
    ("2.50", [
        ("Pro 2: the random dead microphone, fixed",
         "THE PRO II: a random dead microphone, found and fixed - a software factory reset followed "
         "by a show import left the channel silent with every control reading correct, which had "
         "been written off as a glitch twice. Restoring the unit's own backup works properly. Any "
         "SMART pad can be played from the keyboard, and controls no longer go dead while a pad "
         "plays. Global keyboard shortcuts, which can now be backed up with everything else. Web UI "
         "authentication. WAV or MP3 as a real control. Help & About rewritten. Dropdowns that "
         "change the audio wait for an Apply, so arrowing through one no longer changes the sound. "
         "Mute and solo for the virtual faders. Stereo linking two mic inputs. Wireless mic mute, "
         "and two side effects the desk used to perform silently are now spoken. Plugging a drive "
         "in says \"Recording now available\" instead of \"Recording stopped\"."),

        ("Duo: everything the Pro 2 can do",
         "THE DUO REACHED FULL PARITY: it holds every capability the Pro II does. Its mic gain and "
         "line level actually do something (they wrote a dead address for two months), it reads its "
         "inputs correctly, and it gained the Device settings page, the network page both ways, "
         "stereo linking, virtual fader and monitor levels, moving a channel to another fader, the "
         "Recording page and the desk's own show backups. Nobody has yet witnessed a Duo record or "
         "write a show; both need storage in that desk."),
    ]),
    ("2.10", [
        ("The desk's own backups arrived",
         "The desk's own backups (export, restore, delete and a software factory reset), a profile "
         "restore that offers CLEAN or MERGE, wifi scanning with a picker, the Recording page and "
         "its multitrack controls, a writable Network page, auto gain, the per-channel level check, "
         "mix schemes, the four-tab Routing page and the six-tab Device page."),

        ("Under the surface: a real parser for the desk's model",
         "Under it: the model dump is read by a real TREE PARSER and every write addresses by tree "
         "path. The SMART pads bus is a channel now, so its processing can be set and a profile "
         "carries it. Fixes: a profile restore wrote the mic gain before the mic type and lost it; "
         "a pad backup could start before the pad volume was readable; backup dates, recording "
         "times and several controls that fell out of the tab order."),
    ]),
    ("2.00", [
        ("RODECaster Duo support",
         "RODECaster Duo support added (full Pro II + Duo parity). First versioned release."),
    ]),
]
