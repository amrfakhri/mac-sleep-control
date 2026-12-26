# Mac Sleep Control for Home Assistant

Keep a Mac awake, put it to sleep, or dim its screen from a Home Assistant card.
It can also stay awake only while Claude Code is working, then go to sleep.

**This is an early version (0.1.0).** Expect rough edges.

## What you need

- Home Assistant 2026.12 or newer.
- A Mac laptop. Intel Macs and desktop Macs may work but haven't been tested.
- Apple's Command Line Tools on the Mac. The installer tells you if they are missing.

## Placeholders in this guide

Replace these with your own values:

| Placeholder | What to put there | Where to find it |
|---|---|---|
| `My Mac` | Any name for your Mac | You choose it when you add the Mac |
| `http://YOUR-HOME-ASSISTANT:8123` | The address you open Home Assistant with | Your browser's address bar, without anything after the port or domain |
| `YOUR-PAIRING-CODE` | The long code Home Assistant shows | When you add the Mac, and later under **Configure** |
| `YOUR_DEVICE_ID` | Home Assistant's own ID for the Mac | Open the Mac under **Settings > Devices & services**. It is the last part of the page's address |

You only need `YOUR_DEVICE_ID` for the written examples below. The dashboard editor fills it in for you.

## Set it up

**1. Home Assistant**

1. Copy the folder `custom_components/mac_sleep_control` into the `custom_components`
   folder next to your `configuration.yaml`. Create that folder if it isn't there.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Mac Sleep Control**.
4. Enter a name (`My Mac`) and check the address (`http://YOUR-HOME-ASSISTANT:8123`).
   Home Assistant fills in the address it knows.
5. Copy the pairing code it shows (`YOUR-PAIRING-CODE`).

If the Mac also leaves home, use your outside `https://` address. Otherwise the Mac
only connects at home.

**2. The Mac**

Open Terminal in this folder and run:

```bash
./install.sh
```

Paste `YOUR-PAIRING-CODE` when it asks, press Return, then answer two questions:

- **Claude Code:** whether it may check when Claude is working. Say no if you don't use it.
- **Restart and shut down:** whether Home Assistant may do that. No is the safe answer.

To change an answer later, run it again and press Return at the pairing code.

**3. The card**

Edit a dashboard, choose **Add card**, search for **Mac Sleep Card** and pick your Mac.
Reload the page first if the card isn't listed.

Or write it yourself:

```yaml
type: custom:mac-sleep-card
device_id: YOUR_DEVICE_ID
name: My Mac  # optional
```

## How to use it

- **Keep the Mac awake for a long job:** tap **Always awake**. Tap **Limit** to end it after some hours.
- **Let Claude Code finish overnight:** tap **For Claude**, then **Sleep when Claude finishes**.
- **Fall asleep to a video:** tap a **Sleep timer**. **Cancel** appears while it runs.
- **Show something on the screen:** tap **Keep on**, and tap it again when you're done.
- **Save battery without sleeping:** tap **Go dark**, then **Light up** to get the picture back.
- **Find the Mac:** tap **Find**. It plays a loud sound three times.
- **Sleep, Restart, Turn off:** tap twice. The second tap confirms.

You can also use everything in automations. This one starts a 30-minute sleep timer at 23:00:

```yaml
alias: Mac sleep timer at night
triggers:
  - trigger: time
    at: "23:00:00"
actions:
  - action: mac_sleep_control.sleep_in
    data:
      device_id: YOUR_DEVICE_ID
      minutes: 30
```

## What each control does

| Control | Effect |
|---|---|
| Normal | macOS decides, as usual |
| For Claude | The Mac stays awake while Claude Code works. The screen can still turn off |
| Always awake | The Mac stays awake, with a time limit if you set one |
| Sleep when Claude finishes | Sleeps once, after Claude has been quiet for 3 minutes and nobody has used the Mac for 5 |
| Sleep timer | Sleeps after the time you choose, with a warning one minute before |
| Keep on | The screen stays on, so the Mac doesn't lock by itself. Ends after 2 hours unless you change the limit |
| Go dark, Brightness | Turns the light of the built-in screen off, or changes it |

Buttons take up to about 10 seconds to reach the Mac.

## Good to know

- **Keep on leaves the Mac unlocked.** Don't use it where others can reach the Mac.
- On battery below 20%, the Mac is always allowed to sleep.
- Closing the lid still puts the Mac to sleep.
- A sleeping Mac can't be woken from the card.
- Anyone who can use your Home Assistant can use this card.
- No macOS setting is changed. When the helper stops, everything is back to normal.
- Screen brightness uses a part of macOS that Apple doesn't document, so a macOS update could break it.

## Privacy and safety

- The Mac talks only to your own Home Assistant. Nothing goes anywhere else.
- It sends battery, processor, memory, storage and screen readings, the Mac model and
  macOS version, and the names of apps that keep the Mac awake.
- The Claude check looks at when Claude Code's files last changed and whether it is
  running a command. It never reads your conversations.
- Every message is signed with a key inside the pairing code, so others on your network
  can't send commands. With an `http://` address they could still read the messages.
- Treat the pairing code like a password. If it leaks, delete the Mac in Home Assistant
  and pair it again.

## If something is wrong

The helper writes down what it does here:

```bash
open "$HOME/Library/Application Support/MacSleepControl/helper.log"
```

- **"this Mac isn't known there":** the Mac was removed in Home Assistant, or it is still starting.
- **"the pairing code doesn't match":** run `./install.sh` again with a new code.
- **The Mac woke up right after going to sleep:** the helper tries again up to three times,
  unless somebody is using the Mac.

When you report a problem, include the last lines of that file and the download from
**Settings > Devices & services > Mac Sleep Control > Download diagnostics**. The download
leaves out your address and key.

## Remove it

```bash
./uninstall.sh
```

Then delete the Mac under **Settings > Devices & services > Mac Sleep Control**.

## For developers

```bash
python3 -m unittest discover tests
```

This is an independent project. It isn't made or endorsed by Apple, Anthropic or Home Assistant.

## Licence

[MIT](LICENSE)
