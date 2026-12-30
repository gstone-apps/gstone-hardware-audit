# gStone: How to prepare a USB stick

**Please read this first**

Formatting erases everything on the drive you choose, and it can't be undone. If you pick the wrong drive, such as your computer's own disk or a backup drive, you could lose your files or stop your computer from starting.

- Only carry on if you're comfortable doing this. If you're not sure, ask someone you trust to help.
- Unplug every other USB drive before you start, so only the stick is showing.
- Check the drive's name and size before you click Format.
- Copy anything you want to keep off the stick first.

These steps are offered free, in good faith, and without warranty, as with the rest of this GPLv3 app. You follow them at your own risk, and gStone can't be responsible for any lost data or damage.

---

Your USB stick is formatted as FAT32. That's an old format that won't let programs run from it, so it needs switching to exFAT. It only takes a minute.

## Linux Mint, Ubuntu and most desktops (the Disks app)

1. Plug in the USB stick.
2. Open your app menu, search for **Disks**, and open it.
3. On the left, click your USB stick. Check that the size matches your stick (for example 16 GB).
4. Click the small **cogs** button under the picture of the stick.
5. Choose **Format Partition…**
6. Type a name, such as `GSTONE`.
7. Choose **Other**, then click **Next**.
8. Choose **exFAT**, then click **Next**.
9. Click **Format**. Type your password if it asks.
10. When it finishes, unplug the stick and plug it back in.

## KDE (the KDE Partition Manager app)

1. Open **KDE Partition Manager** and type your password.
2. On the left, click your USB stick (check the size).
3. Right-click the partition and choose **Format**.
4. Pick **exfat** and click **OK**.
5. Click **Apply** at the top, then **Apply Pending Operations**.

## Doesn't offer exFAT?

Open a terminal and type:
- Mint or Ubuntu: `sudo apt install exfatprogs`
- Arch or EndeavourOS: `sudo pacman -S exfatprogs`

## All done

Open gStone Hardware Audit again and choose **Prepare Collector Folder…**
