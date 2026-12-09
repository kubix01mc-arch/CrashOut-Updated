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

The desktop game includes **Standard** Solo and Teams play. Choose Teams under
Standard, enter a player count of 2 or more, and have each player enter a team
name and player name after crafting a deck. Players using the same team name
join together. Healing cards can heal teammates without applying their damage
or marks to them. In Card Lab, Player 1 can choose **Random All** to generate a
random deck for every player before names are collected.

The **Survival Draft** mode starts new player names with 500 Jelly Beans and
saves each balance locally between games. Players bid on cards in an ascending
auction, can pass on individual cards, and receive a free Mercy card after
filling the configured deck. During battle, each kill earns 50 Jelly Beans and
a win earns 100. Players can offer one card for one of another player's cards;
the exchange completes only if the recipient accepts.

The desktop game also includes the cooperative **Zombie Tower** mode.
Floor 1 starts with one 500-HP Zombie, and floor N contains N Zombies. Each new floor,
Zombies gain 50 HP and their attacks gain 10 damage (starting at 50); survivors
gain 50 max HP and heal 100 HP, up to their new maximum. Zombies target a random
living player and display a key symbol on their HUD card.

At match start, players receive randomized roles. Rogue deals double damage,
Tank takes half damage, Assassin starts with double current and max HP, and
Mage receives two extra random unique-effect cards. Roles do not repeat
until all four have been dealt. Defeating a floor unlocks the next one; the Zombies
win if all players are eliminated.

To start the browser game on your computer or local Wi-Fi:

```powershell
python -m pip install -r requirements-browser.txt
python play.py browser
```

The browser game supports Standard Solo and Teams, Survival Draft, and
cooperative Zombie Tower, including Random Deck, deck import/export, surrender,
match timing, leaderboards, and the special-card effects. The host can use
Random All to generate every deck and start the match. Open the local URL
printed by the server. Players on the same Wi-Fi can use the host computer's
LAN URL. Keep the server running while playing.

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
