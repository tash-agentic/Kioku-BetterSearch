# Kioku BetterSearch

Search decks, tags, fields and card types in Kioku and Desktop Anki. Type `tag:` or `deck:` in the Browser to open a filter, or open the **Kioku BetterSearch** menu for multiline search and history.

## Installing and updating

In **Tools → Add-ons → Install from file**, choose the Kioku BetterSearch `.ankiaddon` and restart Kioku or Anki. Keep **mobile mode** on **auto** for iPhone detection.

Kioku BetterSearch uses the separate package `kioku_bettersearch`. AnkiWeb updates for the original BetterSearch cannot replace this package. Install future builds from this fork using **Install from file**. See the [settings guide](src/config.md).

## Switching from a build named BetterSearch

1. Before switching, note any settings you changed or save a copy with **BetterSearch → AddonSettings → More → Export**.
2. Install Kioku BetterSearch and restart. The package declares a conflict with the original so Anki disables the old copy. Check that only **Kioku BetterSearch** is enabled.
3. Reapply any custom settings under **Kioku BetterSearch → AddonSettings**. The two packages keep separate settings.
4. Once the new copy works, remove only the old **BetterSearch** entry from **Tools → Add-ons** to stop its AnkiWeb update prompts. A disabled copy can still appear in update checks.

## Credits

This is an independent fork of [BetterSearch by ijgnd](https://github.com/ijgnd/anki__BetterSearch). See the [copyright and license notices](src/__init__.py).
