# gStone Hardware Audit

**Hardware Database or insurance information?**

More gStone apps: https://gstone-apps.github.io/

![How gStone Hardware Audit gathers household hardware: a network scan, a USB collector on other computers, and adding items by hand.](docs/diagrams/how-it-gathers.png)

Why not both? I'm crap at keeping records and at the same time I have a fair amount of IT kit, so I created this app to do both. You get a day-to-day hardware audit tool on the one hand. On the other, if your house is burgled, or there's a fire or flood, you can give your insurer the make, model and serial numbers for everything you're claiming for.

Once you've got a complete inventory, save the PDF and keep a copy online or away from home, or print it. Do this a couple of times a year and you're well armed if the worst happens.

**Note:** I'd strongly suggest also taking pictures of the equipment in situ and saving these away from home. A picture is worth a thousand words and backs up the PDF. Let's face it, insurance companies don't like paying out, so the more info you have, the more you knock down their defences.

**So what does it do?**

- **Scans your computer** and lists the PC, its drives, screens, network cards, USB drives, Bluetooth headphones and speakers, and wireless keyboards and mice, all with serial numbers where the computer can read them.
- **Tries to find other devices on your home network**, so you can scan your other Linux computers (once SSH is set up) or quickly add TVs, printers and consoles by hand.
- **Collects from your other computers** with a simple double-click collector on an exFAT USB stick (the app explains how if yours isn't) or a cloud folder (kDrive, Dropbox and so on), with no setup needed on them. Just run it, save, and import.
- **Prints an insurance-ready PDF** of your whole list, or just one machine, plus CSV and web page exports.
- **Backs up your list** to a synced folder or a USB drive kept away from the house, with an automatic daily backup whenever your list changes.
- **Private by design.** Nothing is ever sent to the internet or to us.

Add anything else you own with **Add Item**: cameras, bikes, jewellery, whatever matters to you.

*Linux only for now. Bluetooth and wireless keyboard and mouse details are best efforts. Some devices don't report a make or serial, so check the label and fill them in by hand.*

## Screenshots

These pictures use a made-up household list.

![Main list — Dark](docs/screenshots/main-list-dark.png)
![Main list — Light](docs/screenshots/main-list-light.png)

![Find Devices — Dark](docs/screenshots/find-devices-dark.png)
![Find Devices — Light](docs/screenshots/find-devices-light.png)

![Collector — Dark](docs/screenshots/collector-dark.png)
![Collector — Light](docs/screenshots/collector-light.png)

![PDF page — Dark](docs/screenshots/pdf-page-dark.png)
![PDF page — Light](docs/screenshots/pdf-page-light.png)

## Install

1. Download `gStone-Hardware-Audit-x.x-x86_64.AppImage` from [Releases](https://github.com/gstone-apps/gstone-hardware-audit/releases/latest) or [AppImageHub](https://www.appimagehub.com/p/2385947/)
2. Right-click it, open Properties, and tick **Allow executing as program** (or run `chmod +x gStone-Hardware-Audit-*.AppImage`)
3. Double-click it to start

## Collector on another computer

1. Open **Collect & Backup ▾**, click **Prepare Collector Folder…**, and pick a USB stick or a cloud folder from the list. You can also choose another folder. If the stick is formatted as FAT32, the collector is not copied: FAT32 can't run programs. The app asks whether you want step-by-step instructions to fix it. Yes saves a large-text PDF, **gStone - How to prepare a USB stick.pdf**, in your Downloads folder and opens it. exFAT, NTFS, and Linux formats are prepared as usual.
2. On the other Linux computer, double-click **gStone-Collector**. If nothing happens, right-click it, open Properties, tick **Allow executing file as program**, then double-click again.
3. Check the list, then click **Save**. If the collector is on a USB stick, click **Close & Eject** and wait for the **Safe to unplug** notification before removing it.
4. Back on this computer, click **Import from Folder…** and pick the same USB stick or cloud folder from the list. If that drive or folder has a scans folder, the collector files open from there.

The collector file format is described in `docs/COLLECTOR-FORMAT.md`.

Inventory is saved in `~/.local/share/gstone-hardware-audit/`. The first launch moves an existing list from `~/.local/share/gstone-insurance-audit/` so nothing is left behind.

## Support & Feedback

- **Email:** gstoneapps@protonmail.com

If you care to support my work, it would be greatly appreciated.

- **Buy me a coffee:** [ko-fi.com/fletchgstoneapps](https://ko-fi.com/fletchgstoneapps)

## Licence

GNU General Public License v3.0 (GPLv3). © 2026 Wayne Fletcher (gStone)

---

**How these apps are built:** I design and test every app myself, with Cursor and Grok Bot helping write and review the code. Every release is checked by two separate systems, tested on clean machines before it goes up, and the full source code is open on GitHub for anyone to inspect.
