using System;
using System.Globalization;

namespace Hindsight.UI
{
    // Offense-relative coordinates. Own goal = 0, midfield = 50, opponent goal = 100.
    // This is a pre-snap teaching aid. No outcome, receiver or forecast enters the call.
    public sealed class PlaySituation
    {
        public string Summary, Target, Offense, Defense, Watch, Clock, Error;
        public bool Valid => Error == null;
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        static string Clean(string s) => (s ?? "").Trim().ToUpperInvariant();
        static bool Number(string s, out int n) => int.TryParse(s, NumberStyles.None, Inv, out n);
        static string Display(int spot) => spot == 100 ? "Goal line" : spot == 50 ? "Midfield" :
            spot < 50 ? "Own " + spot : "Opp " + (100 - spot);
        public static string Spot(float normalizedX)
        {
            if (!(normalizedX > 10f && normalizedX < 110f)) return "";
            int spot = (int)Math.Round(normalizedX - 10);
            return spot > 0 && spot < 100 ? Display(spot) : "";
        }

        // The tracked read describes one defender's path. It cannot establish
        // coverage responsibility, a completion, or the correct playbook call.
        public void UseFilm(Hindsight.Data.FilmRead read, MeetingRep rep)
        {
            if(read?.Movement!=true)return;
            string lane=read.lane=="middle"?"inside":"on the offense’s "+read.lane;
            string depth=read.endDepth<0 ? $"{-read.endDepth:0.0} yd into the backfield" : $"{read.endDepth:0.0} yd deep";
            string front=read.front>0 ? $"At least {read.front} aligned near the line inside. " : "";
            string move=read.kind=="shift" ? $"moved {Math.Abs(read.lateral):0.0} yd {(read.lateral<0?"left":"right")}" : $"finished {depth}";
            Defense=$"{front}The defender {lane} started {Math.Max(0,read.startDepth):0.0} yd off the line and {move} by +{read.seconds:0.0}s.";
            if(read.kind=="penetration" && read.rushers>1)
                Defense+=$" {read.rushers} crossed the line.";
            if(!Valid && string.IsNullOrEmpty(rep.down))
            {
                Offense=read.kind=="penetration" ? $"Check the protection {lane}. Identify who can help and where the quarterback can go quickly." :
                    "Check which underneath defender replaces the movement before calling the short throw.";
                Watch=$"At +{read.seconds:0.0}s, what changes {lane}? Confirm the down and distance before deciding how much risk to take.";
            }
            if(!Valid)return;
            bool goal=Summary.Contains("Goal");
            bool conversion=Summary.StartsWith("3rd") || Summary.StartsWith("4th");
            int.TryParse(rep.distance,out int yards);
            string route=goal ? "Work a quick slant across the goal line with a flat route underneath. Check the inside help before throwing." :
                conversion && yards>6 ? "Keep an extra protector for a dig past the sticks. If the rush comes free, take the outlet and make a fourth-down plan." :
                conversion ? "Break a quick option route just past the sticks. Check that the throw beats the closing defender." :
                "Pair a quick slant with a flat route. Throw away from the underneath defender’s leverage.";
            switch(read.kind)
            {
                case "penetration":
                    string protect=read.lane=="middle" ? "Firm up the inside with a guard–center double team if the count allows." :
                        $"Check the {read.lane} edge. Chip with the back before releasing him.";
                    Offense=protect+" "+route;
                    Watch=$"At +{read.seconds:0.0}s, did the defender {lane} beat a block or go unblocked? Who can help without leaving another rusher free?";
                    break;
                case "bail":
                    Offense=goal ? $"Attack the space underneath on the {read.lane} with a speed out at the goal line. Check for a defender rotating down." :
                        conversion && yards>5 ? $"Read the {read.lane} curl at the sticks first. Use the flat only if the receiver has room to convert." :
                        $"Test the {read.lane} cushion with a quick hitch. Deliver on the break if the underneath defender stays inside.";
                    Watch=$"Freeze at +{read.seconds:0.0}s. As the {read.lane} defender gains depth, who can still close on the short throw?";
                    break;
                case "shift":
                    string flow=read.lateral<0?"left":"right";
                    Offense=$"Use motion to draw the same step {flow}. Look back against that movement. "+route;
                    Watch=$"When that defender breaks {flow}, does anyone replace him? Check the passing lane before assuming space opened up.";
                    break;
            }
        }

        static PlaySituation Invalid(string message) => new PlaySituation {Error=message};
        public static PlaySituation Read(MeetingRep r)
        {
            string dn=Clean(r.down);
            if (dn=="1ST" || dn=="2ND" || dn=="3RD" || dn=="4TH") dn=dn.Substring(0,1);
            if (!Number(dn,out int down) || down<1 || down>4) return Invalid("Choose a down from 1 to 4.");
            string dist=Clean(r.distance);
            bool goal=dist=="G" || dist=="GOAL";
            int yards=0;
            if (!goal && (!Number(dist,out yards) || yards<1 || yards>99))
                return Invalid("Enter 1–99 yards to go, or Goal.");
            int spot=-1;
            string ball=Clean(r.ballSpot).Replace(" ","");
            if (ball=="50" || ball=="MIDFIELD") spot=50;
            else if (ball!="")
            {
                if (!(ball.StartsWith("OWN") || ball.StartsWith("OPP")) ||
                    !Number(ball.Substring(3),out var n) || n<1 || n>50)
                    return Invalid("Use Own 35, Opp 8 or 50 for the ball spot.");
                spot=ball.StartsWith("OWN") ? n : 100-n;
            }
            if (spot>=0)
            {
                if (goal) yards=100-spot;
                if (spot+yards>100) return Invalid("The target would be beyond the goal line. Check the spot or enter Goal.");
                goal=spot+yards==100;
            }
            string period=Clean(r.period);
            if (period.StartsWith("Q")) period=period.Substring(1);
            if (period!="" && period!="OT" && (!Number(period,out var q) || q<1 || q>4))
                return Invalid("Use 1–4 or OT for the quarter.");
            int seconds=-1;
            if (Clean(r.clock)!="")
            {
                var p=Clean(r.clock).Split(':');
                if (p.Length!=2 || p[1].Length!=2 || !Number(p[0],out var mm) || !Number(p[1],out var ss) ||
                    mm>15 || ss>=60 || (mm==15 && ss!=0)) return Invalid("Use a game clock from 0:00 to 15:00.");
                seconds=mm*60+ss;
            }
            int margin=0;
            bool scored=Clean(r.margin)!="";
            if (scored && (!int.TryParse(Clean(r.margin), NumberStyles.AllowLeadingSign, Inv, out margin) ||
                           margin < -199 || margin > 199))
                return Invalid("Enter the offense’s score margin. Use -4 when trailing, 0 for tied, +3 when leading.");

            string ordinal=new[]{"","1st","2nd","3rd","4th"}[down];
            string situation=ordinal+" & "+(goal ? "Goal" : yards.ToString(Inv));
            string target=goal ? "Goal line" : spot>=0 ? Display(spot+yards) : yards+" yards from the snap";
            var card=new PlaySituation {
                Summary=situation+(spot>=0 ? "   ·   "+Display(spot) : ""),
                Target=target+(goal && yards>0 ? "   ·   "+yards+" yd" : "")
            };
            bool shortYardage=yards>0 && yards<=2;
            bool late=period=="4" && seconds>=0 && seconds<=120;
            if (goal && !shortYardage)
            {
                card.Offense="Use motion into a bunch. Try a sprint-out with a flat route and a second route across the back line. Keep both targets in bounds.";
                card.Defense="Pass off bunch releases. Keep an outside defender free for the quarterback and close the throwing window at the goal line.";
                card.Watch="Pause at the break. Does the flat defender commit downhill before the back route opens?";
            }
            else if (shortYardage)
            {
                card.Offense="Check the box count. Run duo behind the double team against a light box. Against an extra fitter, check to a quick flat with an inside slant.";
                card.Defense="Fit the interior first. Keep outside leverage on motion and match the quick throw before the "+(goal?"goal line.":"sticks.");
                card.Watch="Freeze before the snap. Who is the extra run defender, and which route replaces him if he steps inside?";
            }
            else if (down>=3 && yards<=6)
            {
                card.Offense="Try a spacing concept. Put the slot’s option route one yard beyond the sticks. Give the quarterback a quick answer if the nickel rushes.";
                card.Defense="Disguise the nickel pressure. Match the slot through the break and force a throw short of the line to gain.";
                card.Watch="Stop at the quarterback’s plant. Does the slot have leverage at the sticks before the rush arrives?";
            }
            else if (down>=3)
            {
                card.Offense="Check protection first. Pair a dig beyond the sticks with a seam to occupy the safety. Against pressure, use a hot route with room to run.";
                card.Defense="Protect the sticks and keep the rush contained. Rally to the checkdown with a second defender on the inside hip.";
                card.Watch="Pause as the dig breaks. Can the quarterback reach it on time? If he checks down, who can stop the conversion?";
            }
            else if (down==2 && yards>=7)
            {
                card.Offense="Use a quick out or a shallow cross against soft leverage. Aim to leave a manageable third down without exposing the quarterback to a long drop.";
                card.Defense="Keep the ball underneath. Close on the first catch and take away the easy run after contact.";
                card.Watch="At the catch, how many yards are still needed and where is the nearest unblocked defender?";
            }
            else
            {
                card.Offense="Start with inside zone and a quick access throw. Count the box and take the perimeter matchup if the defense adds a safety inside.";
                card.Defense="Keep the run fits sound without surrendering the easy perimeter throw. Check who replaces the rotating safety.";
                card.Watch="Freeze before motion and again at the snap. Did the box count or outside leverage change?";
            }
            if (goal && shortYardage)
                card.Watch="Check the point of attack and the flat. Which option crosses the goal line before contact?";
            if (late && scored && margin<0)
                card.Clock=margin<=-4 ? "Trailing late. A field goal alone will not tie it. Check timeouts and protect time for an end-zone attempt." :
                    "Trailing late. Check field-goal range and timeouts. Plan the next stoppage before calling an in-breaking route.";
            else if (late && scored && margin>0)
                card.Clock="Leading late. Check their timeouts. Keep a safe completion in bounds if the clock can run.";
            else if (goal && down>=3)
                card.Clock=down==3 ?
                    "Decide whether to go on fourth down before the snap. If you plan to kick, protect the short field goal and avoid a sack." :
                    "Compare the field goal with one end-zone attempt. On a stop the opponent takes over near its own goal line.";
            else if (down==4)
                card.Clock="Before going for it, compare field position on a stop with the kick or punt option. Check range, score and timeouts.";
            else if (down==3)
                card.Clock="Decide before the snap whether you have two downs. If you plan to punt or kick on fourth, target the sticks now.";
            else
                card.Clock="Check the score, remaining time and timeout count before deciding how much risk to take.";
            if (spot>=0 && spot<=5) card.Clock="Backed up. Prioritize a clean exchange and a fast outlet. "+card.Clock;
            return card;
        }
    }
}
