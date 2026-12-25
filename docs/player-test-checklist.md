# Audiobook player: test checklist

For a build loaded into RAM with `tools/axload.py` (see [audiobook-player.md](audiobook-player.md)).
The player is gone when the camera is switched off; the positions file `ABOOK.DAT` on the card stays.

Note for each line: OK, or what happened instead.

## A. Start and resume

1. Main menu, choose Game. The player opens on the book that was playing last, a few seconds
   before the place where it stopped, and plays by itself.
2. The title is complete and readable. Book number, `vol N`, both times and the bar are shown.

## B. Sound must survive every key

3. Short press on the forward arrow: the time jumps about 30 seconds ahead and the sound goes on.
   The jump can take up to 2 seconds to be heard.
4. Short press on the back arrow: about 30 seconds back, sound goes on.
5. Hold the forward arrow: `vol` goes up one step at a time, to 7 at most. Sound goes on.
6. Hold the back arrow: `vol` goes down, to 1 at least. Sound goes on, only quieter.
7. No click is heard on any key while the player is open.

## C. Play, pause, books

8. OK pauses (`PAUSE`), OK again continues at the same place.
9. The two remaining keys: one goes to the previous book, the other to the next. Which is which?
10. Go to another book, listen 20 seconds, go back to the first one: it continues where it was,
    not from the start.
11. Skip forward repeatedly near the end of a short book until it finishes: `END` is shown, the
    sound stops, nothing else happens. OK then starts that book from the beginning.

## D. Leaving

12. Back key: main menu. The key click is heard again in the menu.
13. The stock music player, a photo and playback of a photo still work.
14. Game again: the same book continues near where it was left.

## E. Power

15. While a book plays, leave the camera alone for longer than the auto power off time
    (Settings, Auto Power Off). It must keep playing. The screen may go dark; any key wakes it.
16. Pause and leave it alone: after the auto power off time the camera switches itself off.
17. Switch on, connect by USB, reload the player, choose Game: the book from step 16 continues
    near where it was paused.
18. Hold the back key while a book plays (power off). After switching on and reloading, the
    position is again close to where it was.

## F. Card

19. Pull the card while a book plays: `NO CARD`, no freeze. Put it back: the list returns and OK
    plays again.

## What to report

- The number of every step that did not behave as written, and what happened.
- For step 9: which physical key does what.
- Anything about the screen that should be bigger, smaller, moved or removed.
