# Sample in Cricsheet format

`900001.csv` and `900001_info.csv` are a **hand-made, invented** two-over-a-side match written
in the Cricsheet ball-by-ball CSV layout, so the loader can be tested without downloading
anything. Teams and players are invented. Real files from https://cricsheet.org/downloads/
(the "CSV" format) can be put in a folder and loaded the same way:

    cricket-lab --db my.db load-cricsheet path/to/folder --bowling-types bowling_types.csv
