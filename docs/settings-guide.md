# Settings guide

[User guide](guide.md) · [Equalizer](equalizer-guide.md) · [Features](features-guide.md)

## Find a setting

Open **Extras → Settings**, then follow the path below. Paths start at Settings.

| To change… | Open |
|---|---|
| Wi-Fi or Bluetooth | **Wi-Fi** or **Bluetooth** |
| AirPlay, DLNA or Wi-Fi Transfer | **Network Services** |
| Main menu or Extras | **Home Screen → Main Menu** or **Home Screen → Extras** |
| Pull-down tiles | **Appearance → Control Center** |
| Library, covers, list navigation or Cover Flow | **Library** |
| Podcast discovery or scrobbling | **Library → Podcasts** or **Library → Scrobbling** |
| Cassette, vinyl, lyrics or idle display | **Now Playing** |
| Equalizer | **Playback → EQ**; see [Equalizer](equalizer-guide.md) |
| Playback, volume or output | **Playback → Playback Settings** |
| Brightness, lock screen or LED | **Display** |
| Button lock, wake or shutdown | **Buttons & Power** |
| Accent colour or background | **Appearance** |
| Battery percentage, charge limit or history | **Battery** |
| Software updates, keyboard, date or language | **General** |
| Startup, screenshots or reset | **Developer** |

<!-- Screenshot: Settings overview showing categories and current values. -->

## Settings reference

Grey values on the right show the current setting. **All System Settings** opens the player's full
stock list, including Firmware Update, Regulatory, Format Storage and Reset.

### Wi-Fi

1. Open **Settings → Wi-Fi** and turn it on.
2. Choose a nearby network, or **Other…** for a hidden one.
3. Tap a network's info icon to see its full name. A saved network also offers **Auto-Join** and
   **Forget This Network**.

WPA3 and Enhanced Open are supported. WEP requires the stock Wi-Fi page with the kill switch
[enabled](install.md#disable-m1-music). All System Settings → Wi-Fi opens the same page (stock
with the kill switch).

### Bluetooth

Open **Settings → Bluetooth** to turn it on and choose **Audio Codec**: LDAC HQ, Standard or
Connection, aptX HD, aptX, AAC, SBC HQ or SBC. Changing the codec while connected asks before
reconnecting the device.

- **My Devices** lists paired devices; tap one to connect or disconnect. A check marks the connection.
- **Other Devices** lists nearby devices; tap one to pair and connect, or use **Search Again**.
- A paired device's info icon opens Connect or Disconnect, **Headset Volume** while connected,
  **Forget This Device**, and its full name.

Wi-Fi and Bluetooth can run together. Turning one on while the other is on warns that Bluetooth
audio may stutter. All System Settings → Bluetooth opens the same page (stock with the kill switch).

### Network Services

**AirPlay** and **DLNA** are switches; **SyncLink** opens the stock page. For card management in
a browser, open **Wi-Fi Transfer**; see [Wi-Fi Transfer](features-guide.md#wi-fi-transfer).

### Home Screen and Control Center

| To change… | Open |
|---|---|
| Main menu | **Settings → Home Screen → Main Menu** |
| Items in Extras | **Settings → Home Screen → Extras** |
| Recent Albums or Daily Mix | **Settings → Home Screen** |
| Pull-down tiles | **Settings → Appearance → Control Center** |

Settings remains accessible when Extras items are hidden. **Regenerate Daily Mix** takes effect
on the next Home visit.

Control Center holds up to eight tiles. Sleep Timer, Settings, Equalizer, Power Off, AirPlay and
DLNA are available but hidden until enabled. **Sleep Timer** opens the same page as Now Playing's
More page. **Power Off** asks for confirmation. AirPlay and DLNA require Wi-Fi; the pull-down
stays open after a tap, and those tiles cannot be used during an AirPlay session. The Playback
Settings tile opens its hub and is dimmed on the hub and its Volume & Sound and Output pages.

### Library

| Setting | What it does |
|---|---|
| Update Library | Scan the card for music. |
| Rebuild Covers | Rebuild cached album artwork. |
| Split Artists | List songs under each tagged artist; choose separators. See [Split Artists](library-guide.md#split-artists). |
| Index Rail / Section Headers | Show the rail and section letters on supported lists; both are on by default. Albums in Year order use a decades rail in the list. |
| Folder Album Cover | Show available covers in Folders; on by default. |
| Cover Flow / Volume Buttons | Choose landscape orientation or use the volume buttons to browse albums. |
| Podcasts | Choose discovery, directory and region. Directory and region are unavailable when discovery is off. |
| Scrobbling | Configure listening history uploads; see [Scrobbling](features-guide.md#scrobbling). |

Podcast searches use the chosen directory, Apple Podcasts or Podcast Index; Discover charts
always come from Apple.

Home builds missing covers and measures track lengths in the background. Its progress pill's **×**
stops the work until the next restart. **Rebuild Covers** asks first and rebuilds every cover.

### Now Playing

| Setting | Choices |
|---|---|
| Cassette Theme | Normal, Chrome, Metal or Auto (default). Auto chooses by audio quality; a change applies when Cassette Mode next opens. Hi-res and DSD get a gold sticker in every theme. |
| Vinyl Record / Base | Choose the record and base colours. |
| Lyrics Text Size | Small, Medium or Large (default); an open Now Playing updates when you return to it. |
| Idle Display | Off, Album Cover, Cassette, Vinyl, Lyrics or VU Meter after 10 seconds. Off is the same switch as Playback Settings → Cover mode. |

### Playback

Open **Settings → Playback → EQ** for the [equalizer](equalizer-guide.md), or
**Playback Settings** for these options:

| Page | Settings |
|---|---|
| Playback Settings | Play Mode, Gapless, Resume, Folder Skip and Continue Playing. |
| Volume & Sound | Gain, Max Volume, Default Volume, ReplayGain, Channel Balance, Mono Audio and Crossfeed. |
| Output | Digital Filter, DSD Output Mode, USB Mode, USB Volume and Digital Output. |

| Setting | What it does |
|---|---|
| Play Mode | List Play, Repeat Track, Shuffle or Repeat All. |
| Resume | Off, Track or Location: choose where playback resumes after a restart. |
| Continue Playing | **Next Albums** continues through the current album order after an album started from Albums, an artist's albums or Cover Flow. It does not apply to Songs or Search, or while Repeat or Shuffle is on. There is a short gap between albums. |
| Gain | Low or High; unavailable on Line Out. |
| Max Volume | Set a limit from 0 to 100. The volume keys stop there, and a higher current volume is lowered immediately. |
| Default Volume | Set the volume for the next start, or enable **Volume Memory** to keep the last volume instead. |
| ReplayGain | Off, Track or Album. |
| Channel Balance | Move the balance left or right; no effect on Line Out or USB audio. |
| Mono Audio | Both channels play the same mix on every output, even with EQ off. |
| Crossfeed | Off, Low, Medium or High; mixes a little of the other channel into each ear. For headphones and Bluetooth, not Line Out, USB DAC or DSD. |
| DSD Output Mode | D2P, DOP or Native. On a USB DAC, changing it restarts the song at the current position. |
| USB Volume | Fixed or Variable. |

### General

- **About** shows firmware, device, network and storage details. **Software Update** is a separate
  row beside it; see [Software update](#software-update).
- **Date & Time**: Set Automatically syncs over Wi-Fi. Time Zone can always be changed; Date and
  Time can be set while automatic time is off. **24-Hour Time** changes the clock display.
- **Keyboards**: English is always on. Chinese (Pinyin) adds a language key and candidates above
  the keys: swipe sideways, or press space to select the first. Tidal Search uses this keyboard too;
  Search hides it and a tap on the search bar brings it back.
- **Language** lists the 13 languages in their own writing. A choice switches the player and returns
  to Home.

### Display

- Brightness and **Screen Timeout**: Never, 15 s, 30 s, 1 min or 5 min.
- **Lock Screen**: enable it, show the time and choose Large Cover or Mini Player. For wallpaper,
  put up to five JPG or PNG pictures in `lockscreenimage` on the card, each 320 × 480 and under
  1 MB, then choose one under Wallpaper.
- **Screen Rotation** turns the screen upside down and keeps the choice after a restart.
- **LED Light**: Off, Green, Blue or Dynamic; **Follow Screen** turns it off with the screen.
  Dynamic follows the music and offers six themes. Reference shows sample rate as colour; Gentle
  Breathe, Heartbeat and Lighthouse animate it, while Candle and Wave use their own colours. The
  light fades on pause and replaces the charging light during playback.

### Appearance

**Background** is Black or Tinted; Tinted washes the dark greys with the chosen accent. **Accent**
chooses Neutral, Red, Orange, Green, Teal, Purple or Champagne and applies at once. **Control Center**
customizes the pull-down tiles; see [Home Screen and Control Center](#home-screen-and-control-center).

### Buttons & Power

**Button Lock** applies while the screen is off, and is the same setting as the Control Center
key-lock tile. **Tap to Wake** uses one or two taps depending on the touch panel. Auto-Standby and
Auto-Shutdown cannot both be on. **Car Mode** resumes the last track at start, disables those
automatic power options and ignores USB connections.

### Battery

**Percentage** shows the exact charge in the status bar and on the lock screen; it is off
by default. **Beside Icon** puts the number next to the battery icon; **Number Only** shows the
number alone in the icon's place, green while charging and red when low. **Charge Limit** stops charging at 80, 85, 90 or 95% while the player is on and resumes
about 5% lower. At 100% there is no limit; a switched-off player charges fully.

**Battery History** opens its own page. Its switch is off by default; enabling it records the last
24 hours of battery level and activity, and turning it off deletes the history. Once recording:

- **Since Last Charge** shows the unplugged time and level (or when recording began on battery),
  current level and time on battery. Its bar estimates time and battery used for Screen On,
  Playing with Screen Off and Standby. The counters stop while charging.
- **Last 24 Hours** shows half-hour battery level bars, green while charging and red at 20% or less.
  Missing data leaves a gap.
- **Activity** shows screen-on and screen-off playing time by hour, with charging hours marked.

The estimates use the gauge's whole percentages. The card and charts appear once the first
15-minute interval with data has closed.

### Developer

- **Startup**: Boot to M1+ Music chooses the startup screen; Open Shanling Home returns to stock Home.
- **Tools → Screenshot**: confirm with a 5 s or 10 s delay, then leave the page to capture another
  screen. Cancel during the countdown if needed. Pictures go in the card's `screenshots` folder.
- **Tools → Cache**: view cover counts and current work, and measured track durations. Clear Track
  Durations removes stored measurements. Clear Cover Cache asks first and Home regenerates covers.
  Builds before this one kept artist photos in `.m1plus/artists` on the card; nothing uses that
  folder now, so you can delete it by hand.
- **Tools → Settings Files**: tap a file to delete it. Unsupported Files removes leftovers of older builds.
- **Reset → Reset All Settings** asks for confirmation and deletes the settings files. Restart the
  player to apply the reset.

### Software update

Connect to Wi-Fi and open **Settings → General → Software Update** (the row under About).

1. Tap **Check for Update**. Open **Release Notes** to see what changed.
2. Tap **Download and Install**, then confirm the download.
3. Follow the firmware's update confirmation when the download finishes.

The download is about 55 MB and needs 110 MB of free card space. A completed download replaces
`update.bin` on the card. The progress popup's **Cancel** button (or Back) stops the download
and keeps the old file.

The firmware's own TF card update handles confirmation, battery checks, checksums and flashing.
If you decline its confirmation, the page offers **Install** again and **Check Again**.
