# Kioku BetterSearch

Type `tag:`, `deck:`, `card:` or `note:` in the Browser to open a filter. Use `xx` or `all:` to search decks and tags together. Choose a result and tap **OK**, or use **Cancel** or **Esc** to leave the search unchanged.

## Settings

- **misc → mobile mode** defaults to **auto**. Choose **on** to preview the mobile controls on desktop or **off** to use the desktop dialogs.
- **Auto-search** in a filter runs the search when you confirm. Leave it unchecked to keep editing.
- **Browser shortcuts** and **custom search operators** control which keys and typed terms open each dialog.
- **Advanced Settings → More → Import** loads an exported settings file. Settings missing from the file keep their current value. If the file contains an invalid value, nothing is changed and a message lists what to fix.

## Updates

Get the first **kioku-better-search.ankiaddon** from [GitHub Releases](https://github.com/tash-agentic/Kioku-BetterSearch/releases/latest). The independent package uses public GitHub downloads without credentials.

Open **Add-ons**, select **Kioku BetterSearch**, and click **Config**. The **General** tab shows the installed version and update settings. **Update Channel** defaults to **Stable**, which is recommended for regular users. Choose **Nightly** to install automatic builds published from new pull requests; those builds may include experimental changes. Switching back to Stable never downgrades an already installed Nightly build.

**Automatic updates on startup** is on by default. When it is enabled, Kioku BetterSearch checks for updates on every Anki launch. Use **Check for Updates Now** in the **General** tab or **Tools → Check for Updates (Kioku BetterSearch)** to check immediately even if automatic checks are off. Restart after installation. Updates replace add-on code and preserve meta.json and user_files. Checksums detect damaged downloads. You trust the maintainers of this repository to publish executable code.

## Background

TheAnKing's videos demonstrate earlier versions of the original add-on. Some controls have changed.

- [Anki: Better Searching Tools](https://www.youtube.com/watch?v=PlcsNIsYc7k)
- [Anki: How to Find Cards and Tags in the Browser](https://www.youtube.com/watch?v=NHpl-j9pULU)
