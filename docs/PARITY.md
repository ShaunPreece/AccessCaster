# AccessCaster: the parity target

**THE FULL FEATURE UNIVERSE OF THE RODECASTER PRO II AND THE RODE APP: everything an accessible
replacement would have to be able to do.** This is what we are aiming AT, not a record of where we
have got to.

**ONE LINE PER BEHAVIOUR, NOT PER FEATURE.** Where a control has several states, or the operator
needs to know something as well as change it, each gets its own line. A line that names a feature
hides the states inside it, and a missing state is invisible until somebody tries it.

**THERE IS NO STATUS COLUMN, and that is the point.** What is BUILT is demonstrated by the app
itself; what is NEXT is tracked privately. A hand-maintained status goes stale within weeks; a target
list does not, because the desk's feature set barely changes.

**WHERE IT COMES FROM, because it changes how much to trust a line.** RODE's user guide for the Pro
II (`rode.com/en-us/user-guides/rodecaster-pro-ii`) and for the Duo, and RODE's help articles on
CallMe and Virtual Devices, read in full on 11th December 2026; cross-checked against the desk's own
property table and a self-drive sweep of the app's screens. The guide is a good map of the TERRITORY
and an unreliable map of the MECHANISM: it is silent on roughly one feature in eight (anything with
no control of its own, and readable state generally), and wrong about how a fair number of the rest
actually work. So treat a line here as "this exists and we want it", never as a description of how
it works.

**Nothing about mechanism belongs in this file.** How something behaves goes in
`PROJECT_GUIDE.md`; byte-level detail in `RODECASTER_PROTOCOL.txt`; pads and voice-FX in
`SOUNDPADS.md`; every property the desk exposes in the generated `PROPERTY_LIST_<DESK>.md`.

**NOT EVERY SCREEN OF THE RODE APP HAS BEEN ENUMERATED.** The app sweep covered the mixer and
device-settings screens; the recordings area was never reached, because Transfer Recordings is
greyed out with no card in. So a claim about an app screen that is not below has no source behind
it and must be checked against the app before it is believed.

## Channel input

- Mic type from the mic locker, which sets gain, voicing and phantom power together
- Universal dynamic and universal condenser types, for a mic the locker does not list
- Line-in and Instrument input types
- Mic gain (preamp level), up and down
- Input level for the Bluetooth, USB, Chat and CallMe channels
- 48V phantom power, on and off by hand
- Polarity / phase
- Channel colour

## Fader assignment

- Assign any source to any fader, physical or virtual: the four inputs, wireless, Bluetooth, the
  SMART pads, USB 1, USB Chat, USB 2, CallMe, and the four virtual devices (Game, Music, A, B)
- Unassign a source from a fader
- Clear all fader assignments
- Reset all faders to the default layout
- Stereo link two adjacent inputs (1+2, 2+3, 3+4) onto one fader
- Unlink a stereo pair
- A linked pair is panned hard left and right, with a level for each side
- A channel's settings follow it when it moves to another fader

## Wireless and USB microphones

- Pair a RODE Series IV wireless transmitter to a channel
- Unpair it
- A paired transmitter's connection, on-board recording, mute and battery state
- A paired transmitter's Gain Assist, Pad and on-board recording settings
- A mic muted at its transmitter, which is not the channel mute
- A RODE USB microphone on USB 2: its own processing controls, in place of the desk's
- A RODE USB microphone's own mute button muting and unmuting the USB 2 channel

## Faders, mute and listen

- Where each physical fader is, read as it moves
- Virtual fader (7-9) level: SET
- Virtual fader level: READ
- Whether a fader is at unity gain
- Mute a channel: SET, on physical and virtual faders alike
- Which channels are muted: READ
- Listen (solo) a channel: SET, heard on headphone 1 only
- Which channels are listened: READ
- Listen mode: After-fader (heard at the fader level) or Pre-fader (heard at unity)
- Back Channel by pressing Listen and Mute together on a channel: it leaves the mix and talks
  off-air with the others in Back Channel

## Metering

- Metering mode: Default or Broadcast
- Each channel's level: is a mic live, is it clipping
- Each side of a stereo-linked pair separately
- Compressor gain reduction on a channel

## On-board processing

- Processing on/off for every INPUT channel, USB, Bluetooth and CallMe included; the SMART pads bus
  has none, and that is the desk's own limit ("You can add processing to any audio channel except
  the SMART pads")
- VoxLab Depth, Sparkle and Punch
- Simple (VoxLab) or Advanced editor
- Advanced: each module on/off: compressor, EQ, de-esser, aural exciter, noise gate, Big Bottom,
  high-pass filter
- Advanced: every parameter of every module
- Panning: on/off and position
- Every parameter spoken in its real unit (dB, Hz, ms)
- Load a preset: Neutral, Podcast Studio, Broadcast, or one of your own
- Save the current processing as a preset of your own
- Delete a preset of your own
- Which preset a channel claims
- Channel Effects: reverb on/off and its parameters
- Channel Effects: echo on/off and its parameters
- Master Compellor on/off (it acts on Main Mix outputs only)
- Master Compellor parameters
- Output Delay, 0 to 2 seconds, in single milliseconds and in steps of 100

## SMART pads: every pad

- Read the pad grid: all eight banks of eight, each pad's type and name
- Fire a pad from software
- Which pads are playing or latched on
- Clear a pad
- Rename a pad
- Pad colour
- Per-pad volume
- Restore factory pads
- Remove sounds no pad uses any more from the desk's pad storage

## Sound pads

- Load a WAV or MP3 onto a pad, replacing any sound already there
- Export a pad's sound to the computer
- Play mode: Toggle, One Shot or Hold
- Loop (not in One Shot)
- Replay or Continue after a stop (Toggle only)
- Trim the start and end
- Fade in and fade out
- Record straight to a pad from the mix, with pause and stop, warned before it overwrites a sound

## FX pads

- Create an FX pad, or assign one of the factory voice-FX recipes
- Which mic channel the pad applies to (one per pad)
- Latching or momentary
- Reverb: on/off, low cut, high cut, size
- Echo: on/off, level, low cut, high cut, delay (up to one second), decay
- Megaphone: on/off, intensity
- Robot: on/off, type (one of three), level
- Voice disguise: on/off
- Pitch shift: on/off, coarse and fine, up to 12 semitones either way

## Mixer-action pads

- Censor: latching or momentary
- Censor: the built-in beep, or a custom sound recorded from the mix, previewed and cleared
- Trash Talk: guests on the USB and Bluetooth mix-minus feeds stop hearing you; latching or
  momentary
- Fade In/Out: fade-out time and fade-in time
- Fade In/Out: Exclude Host, so mic 1 carries on while everything else fades
- Fade In/Out: latching or momentary
- Back Channel: which sources take part (mics, Bluetooth, USB, CallMe)
- Back Channel: latching or momentary
- Ducking: everything but mic 1 drops, by a depth you set
- Ducking: latching or momentary

## MIDI trigger pads

- The default message: a CC on MIDI channel 1, numbered from 0 by pad position
- A custom message: CC or Note, its number, its MIDI channel and its value
- Send On only, Off only, or On when pressed and Off when released

## Routing and outputs

- Each output's mix: Main Mix, Mix-Minus or Custom, for all ten outputs (four headphones, monitor,
  Bluetooth, the recording, USB 1 Main, USB Chat, USB 2)
- Custom sub-mix, each source muted (left out of that output, and its custom level cleared)
- Custom sub-mix, each source linked to its fader, with an offset from it that it keeps as the
  fader moves
- Custom sub-mix, each source unlinked at a level of its own in that output
- Every output's mix, read live
- "Chat = my mic only" co-host preset
- SAVED MIX PRESETS (the output mixes under a name)
- Monitor output level: SET and READ
- Monitor Fixed Output Level (line level, not adjustable)
- Monitor auto-mute when a mic fader is up
- Bluetooth auto-mute when a mic fader is up
- Bluetooth output level, and the Bluetooth and monitor MUTES
- Headphone type, high or low sensitivity, for each of the four headphone outputs
- USB 1 output: stereo, or multitrack pre-fader or post-fader
- USB 1 input: Standard (one stereo device) or Expanded (RODE's four virtual devices, Game, Music,
  A and B, each assignable to a fader)
- RODE's Virtual Devices driver: its Latency and Bypass settings (in the driver's own tray icon)

## Recording

- Start, pause, resume and stop a recording
- Recording state and elapsed time
- REC button mode: a short press pauses, or a short press stops
- Place a marker while recording
- Card recording: stereo, or multitrack pre-fader or post-fader
- Bypass processing on the multitrack channels
- Recording quality / format
- Card or drive inserted, and the recording time left on it
- Erase (format) the card or drive
- Eject the card or drive safely
- The recordings list
- Delete a recording, or several at once
- Copy a recording to the computer
- Play a recording on the desk: play, pause, jump 15 or 30 seconds, skip to a marker
- Trim and fade a recording on the desk, without altering the file

## Device / system / network

- Connection, firmware and device information
- Language (ten)
- Time and date
- Show the time and date on the home screen, or not
- Screen brightness / dim / button LEDs
- Touchscreen haptics
- MIDI control on/off; with it on, the REC button sends CC 17 for a recording program to follow
- Wi-Fi: scan, pick a network, enter its password
- Wi-Fi, Bluetooth and wired connection status
- Network configuration
- Bluetooth: become discoverable, pair and connect a phone or computer
- Shows: New (which reruns the Setup Wizard), Import, Export
- Factory reset (full)
- Firmware: whether an update is available, and installing it from the desk
- The desk's warning that its power supply is too weak
- Button-press announcer (SAPI)
- Test tone generator
- Profiles (our snapshot/restore)

## Live state / readable feedback

- What a blind operator cannot otherwise know
- Bank, encoder press, screen touch, REC press
- What the ENCODER is currently assigned to
- A fader's source changed on the desk
- Anything latched that cannot be seen (pads, emergency mute, what the encoder did)

## Remote guests (CallMe)

- Call hosting on / off; off blocks every incoming call
- Turning hosting off and on again issues a new code
- The desk's CallMe code and guest link
- An incoming call: who is calling
- Answer or decline, into a chosen call slot
- A second caller waiting while one call is live
- Call state per slot: connecting, active, ended and why
- Live call quality: bitrate, packet loss, jitter
- Remaining CallMe minutes, licence tier and renewal date
- Refresh the licence after a change of plan (Check for Licence)
- Call another RODECaster by its code
- Saved RODECaster contacts to call
- End a call
- Extend a call past the one-hour limit on the Lite and standard plans, and hear the warning
- Processing on the CallMe channel

## Duo only

- The headset input (3.5mm TRRS) as a channel of its own
- The headset's earpiece follows headphone 1's mix and level knob
- Two wireless transmitters on the one built-in receiver

## Out of scope (Shaun's call)

- SIP dialling (CallMe Pro only) and Quick Dial pads.
- Desktop-app-only export and distribution presets.
- Beta firmware mode: a beta OS cannot be undone.
