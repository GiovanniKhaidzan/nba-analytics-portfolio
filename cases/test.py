from nba_api.stats.endpoints import playergamelog
from nba_api.stats.static import players

# 1. Cari ID pemain
cari_pemain = players.find_players_by_full_name("Victor Wembanyama")
player_id = cari_pemain[0]["id"]

# 2. Ambil riwayat pertandingan (game log) musim ini
gamelog = playergamelog.PlayerGameLog(player_id=player_id, season="2026-27")
df_games = gamelog.get_data_frames()[0]

# Tampilkan 5 pertandingan terakhir
print(df_games[["GAME_DATE", "MATCHUP", "WL", "PTS", "REB", "AST", "BLK"]].head(100))
pts = df_games["PTS"].sum()
reb = df_games["REB"].sum()
ast = df_games["AST"].sum()
blk = df_games["BLK"].sum()

ptsrata = df_games["PTS"].mean()

print(f"Total Poin Victor Wembanyama musim ini: {pts}")
print(f"Total Rebound Victor Wembanyama musim ini: {reb}")
print(f"Total Assist Victor Wembanyama musim ini: {ast}")
print(f"Total Block Victor Wembanyama musim ini: {blk}")
print(f"Rata-rata Poin Victor Wembanyama musim ini: {float(ptsrata):.2f}")