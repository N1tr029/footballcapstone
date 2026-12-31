using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace Hindsight.UI
{
    /// <summary>CSV exchange with a field-to-column map. Imported rows can
    /// reference existing plays or label new ranges on known local videos.</summary>
    public static class MeetingCsv
    {
        public static readonly string[] Fields = {
            "order","playId","gameId","recordingId","name","label","inFrame","outFrame","fps",
            "down","distance","formation","concept","player","result","positionGroup","tags","notes",
            "prompt","answer","responsibility","rubric","grade","response","start","end","ballSpot","period","clock","margin"
        };
        public static readonly string[] Details = Fields.Skip(9).Where(k=>k!="start" && k!="end").ToArray();
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        static string Key(string value) => new string(value.Where(char.IsLetterOrDigit).Select(char.ToLowerInvariant).ToArray());
        public static string Value(MeetingRep r, string field) => field switch
        {
            "playId" => r.id, "gameId" => r.gameId, "recordingId" => r.recordingId,
            "name" => r.name, "label" => r.label, "down" => r.down, "distance" => r.distance,
            "ballSpot" => r.ballSpot, "period" => r.period, "clock" => r.clock, "margin" => r.margin,
            "formation" => r.formation, "concept" => r.concept, "player" => r.player, "result" => r.result,
            "positionGroup" => r.positionGroup, "tags" => r.tags, "notes" => r.notes,
            "prompt" => r.prompt, "answer" => r.answer, "responsibility" => r.responsibility,
            "rubric" => r.rubric, "grade" => r.grade, "response" => r.response,
            "inFrame" => r.fps>0?r.inFrame.ToString(Inv):"", "outFrame" => r.fps>0?r.outFrame.ToString(Inv):"",
            "fps" => r.fps.ToString("R",Inv), "start" => r.start.ToString("R",Inv), "end" => r.end.ToString("R",Inv), _ => ""
        };

        public static void Set(MeetingRep r, string field, string value)
        {
            switch (field)
            {
                case "gameId": r.gameId=value; break;
                case "label": r.label=value; break;
                case "ballSpot": r.ballSpot=value; break;
                case "period": r.period=value; break;
                case "clock": r.clock=value; break;
                case "margin": r.margin=value; break;
                case "down": r.down=value; break;
                case "distance": r.distance=value; break;
                case "formation": r.formation=value; break;
                case "concept": r.concept=value; break;
                case "player": r.player=value; break;
                case "result": r.result=value; break;
                case "positionGroup": r.positionGroup=value; break;
                case "tags": r.tags=value; break;
                case "notes": r.notes=value; break;
                case "prompt": r.prompt=value; break;
                case "answer": r.answer=value; break;
                case "responsibility": r.responsibility=value; break;
                case "rubric": r.rubric=value; break;
                case "grade": r.grade=value; break;
                case "response": r.response=value; break;
            }
        }

        static bool Formula(string value) => value.Length>0 && "=+-@\t\r\n'".IndexOf(value[0])>=0;
        static string Quote(string value)
        {
            value ??= "";
            if (Formula(value)) value = "'" + value;
            return "\"" + value.Replace("\"","\"\"") + "\"";
        }
        public static string Encode(IEnumerable<MeetingRep> reps)
        {
            var sb = new StringBuilder(string.Join(",",Fields)).Append("\r\n");
            int n=0;
            foreach (var r in reps)
            {
                n++;
                sb.Append(string.Join(",",Fields.Select(k => Quote(k=="order" ? n.ToString(Inv) : Value(r,k))))).Append("\r\n");
            }
            return sb.ToString();
        }

        public static List<string[]> Parse(string csv)
        {
            if (string.IsNullOrWhiteSpace(csv)) throw new InvalidDataException("Choose a CSV with column names.");
            csv=csv.TrimStart('\uFEFF');
            var rows = new List<string[]>();
            var row = new List<string>();
            var value = new StringBuilder();
            bool quoted=false, closed=false;
            for(int i=0;i<=csv.Length;i++)
            {
                char c=i<csv.Length?csv[i]:'\n';
                if(quoted)
                {
                    if(c!='"') value.Append(c);
                    else if(i+1<csv.Length && csv[i+1]=='"'){value.Append('"');i++;}
                    else {quoted=false;closed=true;}
                    continue;
                }
                if(c==',' || c=='\n' || c=='\r')
                {
                    string cell=value.ToString();
                    if(cell.Length>1 && cell[0]=='\'' && Formula(cell.Substring(1))) cell=cell.Substring(1);
                    row.Add(cell);value.Clear();closed=false;
                    if(c==',') continue;
                    if(row.Count>1 || !string.IsNullOrEmpty(row[0])) rows.Add(row.ToArray());
                    row.Clear();
                    if(c=='\r' && i+1<csv.Length && csv[i+1]=='\n') i++;
                }
                else if(!closed && c=='"' && value.Length==0)quoted=true;
                else if(closed || c=='"')throw new InvalidDataException("Invalid CSV quoting.");
                else value.Append(c);
            }
            if(quoted || rows.Count<2 || rows.Any(r => r.Length!=rows[0].Length) ||
                rows[0].Any(string.IsNullOrWhiteSpace) || rows[0].Distinct(StringComparer.OrdinalIgnoreCase).Count()!=rows[0].Length)
                throw new InvalidDataException("Check CSV headers, quoting and column counts.");
            return rows;
        }

        public static Dictionary<string,string> Guess(string[] headers)
        {
            var map = new Dictionary<string,string>();
            foreach(var h in headers)
            {
                string key = Key(h) switch
                {
                    "id" or "repid" => "playid", "rep" or "title" => "label", "call" => "concept",
                    "group" or "position" => "positiongroup", "video" or "filename" => "name",
                    "startframe" => "inframe", "endframe" => "outframe", "assignment" => "responsibility",
                    "spot" => "ballspot", "quarter" => "period", "gameclock" => "clock", "dn" => "down", "dist" => "distance", var k => k
                };
                string field=Array.Find(Fields,f=>Key(f)==key);
                if (field!=null && !map.ContainsKey(field)) map[field]=h;
            }
            return map;
        }

        public static List<MeetingRep> Import(List<MeetingRep> old, string csv, Dictionary<string,string> mapping=null)
        {
            var rows=Parse(csv);
            var map=Guess(rows[0]);
            if(mapping!=null)foreach(var pair in mapping) map[pair.Key]=pair.Value;
            var columns=new Dictionary<string,int>();
            foreach(var pair in map)
            {
                if(string.IsNullOrEmpty(pair.Value))continue;
                int i=Array.IndexOf(rows[0],pair.Value);
                if(i<0 || !Fields.Contains(pair.Key))throw new InvalidDataException("Unknown column for "+pair.Key);
                columns[pair.Key]=i;
            }
            var imported=new List<(int order,MeetingRep rep)>();
            var used=new HashSet<string>();
            for(int n=1;n<rows.Count;n++)
            {
                string Get(string key) => columns.TryGetValue(key,out int c)?rows[n][c]:"";
                string id=Get("playId").Trim();
                var found=old.Find(r=>r.id==id);
                bool hasRange=Get("inFrame")!="" || Get("start")!="";
                if(found==null && id=="" && !hasRange)
                {
                    var same=old.FindAll(r=>r.label==Get("label"));
                    if(same.Count==1)found=same[0];
                }
                var rep=found?.Clone();
                if(rep==null)
                {
                    var candidates=old.Where(r=>Get("recordingId")!="" ? r.recordingId==Get("recordingId") :
                        Get("name")=="" || r.name==Get("name")).ToArray();
                    if(!hasRange || candidates.Select(r=>r.recordingId).Distinct().Count()!=1)
                        throw new InvalidDataException($"Row {n+1} needs an existing play ID or one matching recording and range.");
                    var src=candidates[0];
                    rep=new MeetingRep { id=id!=""?id:Guid.NewGuid().ToString("N"), source=src.source, label="Rep "+n,
                        recordingId=src.recordingId,gameId=src.gameId,name=src.name,media=src.media,
                        fps=src.fps,lastFrame=src.lastFrame,speed=src.speed };
                }
                if(!used.Add(rep.id) || (Get("recordingId")!="" && Get("recordingId")!=rep.recordingId))
                    throw new InvalidDataException($"Row {n+1} has a duplicate or mismatched ID.");
                if(Get("fps")!="" && Math.Abs(float.Parse(Get("fps"),Inv)-rep.fps)>.001f)
                    throw new InvalidDataException($"Row {n+1} frame rate differs from the recording.");
                if(Get("inFrame")!="")
                {
                    rep.inFrame=int.Parse(Get("inFrame"),Inv);
                    rep.outFrame=int.Parse(Get("outFrame"),Inv);
                    rep.FromFrames();
                }
                else if(hasRange)
                {
                    rep.start=float.Parse(Get("start"),Inv);rep.end=float.Parse(Get("end"),Inv);
                    if(rep.start<0 || rep.end*rep.fps>rep.lastFrame+.51f)throw new InvalidDataException("Range outside the recording.");
                    if(rep.fps>0)rep.SetFrames(rep.fps,rep.lastFrame);
                    else if(found==null || rep.start!=found.start || rep.end!=found.end)
                        throw new InvalidDataException("Play the local rep first to confirm its frame rate.");
                }
                foreach (var field in columns.Keys) Set(rep,field,Get(field));
                rep.Check();
                imported.Add((Get("order")=="" ? n : int.Parse(Get("order"),Inv),rep));
            }
            return imported.OrderBy(v=>v.order).Select(v=>v.rep).Concat(old.Where(r=>!used.Contains(r.id))).ToList();
        }
    }
}
