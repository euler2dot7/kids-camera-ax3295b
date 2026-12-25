# Photo quality: what was found

Nothing was changed here. No photo on the card was opened.

- The firmware's working picture size appears to be **640x480**: its state block holds 640 and 480
  (`0x020886fc + 0xa0`), and no larger sensor mode was found. The sensor chip itself was not
  identified, so this is likely, not certain.
- The menu's "Image Quality" sizes are enlargements (values of setting 26, width in the upper
  16 bits): 3M 2400x1344, 5M 3072x1728, 8M 3840x2160, 12M 4768x2688, 20M 6144x3456, 48M 9280x5220.
- Without firmware changes: use 3M, good light, a clean lens, date stamp off.
- Possible firmware changes, not analysed: less JPEG compression; the sensor's sharpening,
  colour and exposure tables; a mode that stores the picture without enlarging it.
- Next step agreed with the owner: two test photos (3M and 12M) of fine detail in good light,
  and permission to look at those two files.
