using System.Collections.Generic;
using UnityEngine;

namespace Hindsight.Playback
{
    /// <summary>
    /// Jersey colors per club. Like a real broadcast, the home team wears its color and the
    /// visitor wears white with team-colored numbers, which keeps similar teams (LA/BUF) apart.
    /// </summary>
    public static class TeamColors
    {
        public readonly struct Kit
        {
            public readonly Color Jersey, Number, Pants, Helmet, Trim;
            public Kit(Color jersey, Color number)
                : this(jersey, number, jersey.grayscale > .82f ? number : Color.white,
                    jersey.grayscale > .82f ? number : jersey, number) { }
            public Kit(Color jersey, Color number, Color pants, Color helmet, Color trim)
            {
                Jersey = jersey; Number = number; Pants = pants; Helmet = helmet; Trim = trim;
            }
        }

        static readonly Color AwayWhite = Hex("F2F2F2");

        /// <summary>The receiver a suggested play recommends; matches the HUD's highlight color.</summary>
        public static readonly Kit Recommended = new(Hex("FFC62F"), Hex("101820"));

        // (home jersey, home number)
        static readonly Dictionary<string, (string jersey, string number)> Clubs = new(System.StringComparer.OrdinalIgnoreCase)
        {
            ["ARI"] = ("97233F", "FFFFFF"), ["ATL"] = ("A71930", "FFFFFF"), ["BAL"] = ("241773", "FFFFFF"),
            ["BUF"] = ("00338D", "FFFFFF"), ["CAR"] = ("0085CA", "FFFFFF"), ["CHI"] = ("0B162A", "C83803"),
            ["CIN"] = ("FB4F14", "000000"), ["CLE"] = ("311D00", "FF3C00"), ["DAL"] = ("003594", "FFFFFF"),
            ["DEN"] = ("FB4F14", "002244"), ["DET"] = ("0076B6", "FFFFFF"), ["GB"] = ("203731", "FFB612"),
            ["HOU"] = ("03202F", "A71930"), ["IND"] = ("002C5F", "FFFFFF"), ["JAX"] = ("006778", "FFFFFF"),
            ["KC"] = ("E31837", "FFFFFF"), ["LA"] = ("003594", "FFA300"), ["LAC"] = ("0080C6", "FFC20E"),
            ["LV"] = ("101010", "A5ACAF"), ["MIA"] = ("008E97", "FFFFFF"), ["MIN"] = ("4F2683", "FFC62F"),
            ["NE"] = ("002244", "FFFFFF"), ["NO"] = ("101820", "D3BC8D"), ["NYG"] = ("0B2265", "FFFFFF"),
            ["NYJ"] = ("125740", "FFFFFF"), ["PHI"] = ("004C54", "FFFFFF"), ["PIT"] = ("101820", "FFB612"),
            ["SEA"] = ("002244", "69BE28"), ["SF"] = ("AA0000", "FFFFFF"), ["TB"] = ("D50A0A", "FFFFFF"),
            ["TEN"] = ("4B92DB", "0C2340"), ["WAS"] = ("5A1414", "FFB612"),
        };

        public static Kit For(string club, bool isHome)
        {
            string group = (club ?? "").ToLowerInvariant();
            if (group == "teama" || group == "kita") return new Kit(Hex("F2BB49"), Hex("302817"));
            if (group == "teamb" || group == "kitb") return new Kit(Hex("39B7EF"), Hex("102731"));
            if (group == "unknown" || group == "?" || group == "") return new Kit(Hex("7A8B98"), Color.white);
            Color primary = Hex("808080"), number = Color.white;
            if (club != null && Clubs.TryGetValue(club, out var c))
            {
                primary = Hex(c.jersey);
                number = Hex(c.number);
            }
            return isHome ? new Kit(primary, number) : new Kit(AwayWhite, primary);
        }

        public static Kit ForPlayer(Data.PlayerInfo player, Data.PlayData play)
        {
            if (play.IsFilm && play.filmKits != null)
                foreach (var kit in play.filmKits)
                {
                    if (kit == null || kit.sampledPlayers < 3 ||
                        !string.Equals(kit.club, player.club, System.StringComparison.OrdinalIgnoreCase) ||
                        !ColorUtility.TryParseHtmlString(kit.jersey ?? "", out var jersey)) continue;
                    // A cropped helmet or an unreadable sleeve should not erase
                    // a sampled jersey. Keep the observed swatches independent.
                    Color readable = jersey.grayscale > .49f ? Hex("101820") : AwayWhite;
                    if (!ColorUtility.TryParseHtmlString(kit.trim ?? "", out var trim)) trim = readable;
                    if (!ColorUtility.TryParseHtmlString(kit.helmet ?? "", out var helmet)) helmet = jersey;
                    if (!ColorUtility.TryParseHtmlString(kit.pants ?? "", out var pants)) pants = AwayWhite;
                    var ink = Mathf.Abs(jersey.grayscale - trim.grayscale) > .46f ? trim : readable;
                    return new Kit(jersey, ink, pants, helmet, trim);
                }
            if (Clubs.ContainsKey(player.club ?? "") || IsSynthetic(player.club))
                return For(player.club, string.IsNullOrEmpty(play.homeTeam) || string.Equals(player.club, play.homeTeam, System.StringComparison.OrdinalIgnoreCase));
            // College/custom clubs also need distinct kits when possession and
            // home/away metadata are unknown. Group identity does not infer role.
            var clubs = new SortedSet<string>(System.StringComparer.OrdinalIgnoreCase);
            foreach (var p in play.players)
                if (!string.IsNullOrEmpty(p.club) && !p.club.Equals("unknown",System.StringComparison.OrdinalIgnoreCase) && p.club != "?") clubs.Add(p.club);
            int index = 0;
            foreach (string club in clubs)
            {
                if (string.Equals(club, player.club, System.StringComparison.OrdinalIgnoreCase))
                    return For(index % 2 == 0 ? "teamA" : "teamB", true);
                index++;
            }
            return For("unknown", true);
        }

        static bool IsSynthetic(string club) => string.IsNullOrEmpty(club) ||
            club.Equals("unknown", System.StringComparison.OrdinalIgnoreCase) || club == "?" ||
            club.Equals("teamA", System.StringComparison.OrdinalIgnoreCase) || club.Equals("teamB", System.StringComparison.OrdinalIgnoreCase) || club.Equals("kitA", System.StringComparison.OrdinalIgnoreCase) || club.Equals("kitB", System.StringComparison.OrdinalIgnoreCase);

        static Color Hex(string hex) => ColorUtility.TryParseHtmlString("#" + hex, out var c) ? c : Color.magenta;
    }
}
