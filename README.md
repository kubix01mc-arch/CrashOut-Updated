# Crash Out

Crash Out is a card battler with a graphical desktop game and a browser game
that supports online multiplayer. The terminal-only game is not included.

## Play on your computer

Use Python 3.10 or newer. From the downloaded project folder, install all
runtime dependencies and launch the graphical desktop game:

```powershell
python -m pip install -r requirements-windowed-online.txt
python play.py
```

The desktop game includes a local **Teams** mode. Enter any player count of 2
or more, then each player enters a team name and their player name after
crafting a deck. Players using the same team name join together. Healing cards
can heal teammates without applying their damage or marks to them.
In Card Lab, Player 1 can choose **Random All** to generate a random deck for
every player before names are collected.

The desktop game also includes a cooperative **Zombies** mode. Wave 1 starts
with one 500-HP zombie. New zombies gain 50 HP per wave, and zombie attacks
gain 10 damage per wave (starting at 50). Zombies target a random living
player. Defeating all zombies ends the wave; players can start the next wave
with the on-screen button. The zombies win if all players are eliminated.

To start the browser game on your computer or local Wi-Fi:

```powershell
python -m pip install -r requirements-browser.txt
python play.py browser
```

Open the local URL printed by the server. Players on the same Wi-Fi can use
the host computer's LAN URL. Keep the server running while playing.

## Play online across networks

Deploy this project to [Vercel](https://vercel.com/) and connect a Redis
database from the Vercel Marketplace. See [BROWSER.md](BROWSER.md) for the
step-by-step setup. After deployment, share the Vercel website URL; friends
can open it from anywhere and join with the six-digit room code.

Vercel closes WebSocket connections after a time limit, so the browser
automatically reconnects and resumes its seat. Rooms expire after six hours
without activity.

## Credits

See [`assets/ATTRIBUTION.txt`](assets/ATTRIBUTION.txt) for the required
attribution for the included bot icon.
