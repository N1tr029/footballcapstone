using System;
using System.Collections.Generic;
using System.IO;
using Hindsight.Data;
using Hindsight.Playback;
using TMPro;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.UI;

namespace Hindsight.UI
{
    /// <summary>Private time-coded notes for the original video, keyed separately from model reviews.</summary>
    public sealed class FilmNotes : MonoBehaviour
    {
        [Serializable] sealed class Note { public float seconds; public string text; }
        [Serializable] sealed class Sheet
        {
            public List<Note> notes = new();
            public List<string> imported = new();
        }
        const int PageSize = 3;
        PlaybackController playback;
        PlayLoader loader;
        TMP_InputField editor;
        TextMeshProUGUI title, counter, hint, saveText;
        Button save, delete, cancel, prev, next, earlier, later;
        readonly Button[] cards = new Button[PageSize];
        readonly TextMeshProUGUI[] stamps = new TextMeshProUGUI[PageSize], labels = new TextMeshProUGUI[PageSize];
        Sheet sheet = new();
        Note editing;
        string file;
        int page;
        float mark = -1;
        bool original;
        float origin;
        readonly List<Note> moments = new();

        public void Init(PlayLoader l, PlaybackController p)
        {
            loader = l;
            playback = p;
            counter = ReviewUi.Text(transform, "", 18, 13, 246, 26, 17, ReviewUi.Mint);
            prev = ButtonAt("Previous", 18, 51, 104, () => Jump(-1));
            next = ButtonAt("Next clip", 132, 51, 104, () => Jump(1));
            title = ReviewUi.Text(transform, "COACH NOTES", 266, 13, 485, 26, 17, ReviewUi.Mint);
            var well = ReviewUi.Panel(transform, "Write note", 266, 49, 360, 48, new Color32(34, 52, 65, 255));
            editor = well.gameObject.AddComponent<TMP_InputField>();
            var text = ReviewUi.Text(well, "", 12, 5, 334, 38, 18);
            var placeholder = ReviewUi.Text(well, "Add a note at this frame", 12, 5, 334, 38, 17, UiStyle.TextMuted);
            text.richText = false;
            text.alignment = placeholder.alignment = TextAlignmentOptions.MidlineLeft;
            text.textWrappingMode = TextWrappingModes.NoWrap;
            editor.textViewport = well;
            editor.textComponent = text;
            editor.placeholder = placeholder;
            editor.characterLimit = 60;
            editor.richText = false;
            editor.onSelect.AddListener(_ => Begin());
            editor.onSubmit.AddListener(_ => Save());
            save = ButtonAt("Save", 634, 51, 80, Save);
            saveText = save.GetComponentInChildren<TextMeshProUGUI>();
            saveText.enableAutoSizing = true;
            saveText.fontSizeMin = 14;
            saveText.fontSizeMax = 17;
            delete = ButtonAt("Delete", 540, 7, 86, Remove);
            cancel = ButtonAt("Cancel", 634, 7, 80, ResetEditor);
            earlier = ButtonAt("<", 732, 35, 40, () => { page--; Refresh(); });
            later = ButtonAt(">", 0, 35, 40, () => { page++; Refresh(); });
            var right = (RectTransform)later.transform;
            right.anchorMin = right.anchorMax = right.pivot = Vector2.one;
            right.anchoredPosition = new Vector2(-12,-35);
            var slots = ReviewUi.Rect(transform, "Saved moments", 784, 10, 0, 96);
            slots.anchorMax = Vector2.one;
            slots.sizeDelta = new Vector2(-842,96);
            hint = ReviewUi.Text(slots, "", 6, 8, 0, 80, 18, UiStyle.TextMuted);
            hint.alignment = TextAlignmentOptions.MidlineLeft;
            hint.rectTransform.anchorMax = Vector2.one;
            hint.rectTransform.sizeDelta = new Vector2(-12,80);
            for(int i=0; i<PageSize; i++)
            {
                int slot = i;
                var card = ReviewUi.Panel(slots, "Saved note", 0, 0, 0, 0, new Color32(34,52,65,255));
                card.anchorMin = new Vector2(i/(float)PageSize,0);
                card.anchorMax = new Vector2((i+1)/(float)PageSize,1);
                card.offsetMin = new Vector2(0,2);
                card.offsetMax = new Vector2(-10,-2);
                cards[i] = card.gameObject.AddComponent<Button>();
                cards[i].targetGraphic = card.GetComponent<Image>();
                cards[i].navigation = new Navigation {mode = Navigation.Mode.None};
                cards[i].onClick.AddListener(() => Recall(slot));
                stamps[i] = ReviewUi.Text(card, "", 14, 9, 165, 23, 16, ReviewUi.Mint);
                labels[i] = ReviewUi.Text(card, "", 14, 35, 0, 52, 17);
                labels[i].richText = false;
                labels[i].rectTransform.anchorMax = Vector2.one;
                labels[i].rectTransform.sizeDelta = new Vector2(-25,52);
            }
            playback.PlayChanged += Load;
        }

        Button ButtonAt(string label, float x, float y, float width, UnityEngine.Events.UnityAction action)
        {
            var button = ReviewUi.Button(transform, label, x, y, width, 44, action);
            button.GetComponentInChildren<TextMeshProUGUI>().fontSize = 17;
            return button;
        }

        static string NoteFile(string key) =>
            Path.Combine(Application.persistentDataPath, "FilmNotes", Hash128.Compute(key) + ".json");

        static Sheet Read(string path)
        {
            if (!File.Exists(path)) return new Sheet();
            var result = JsonUtility.FromJson<Sheet>(File.ReadAllText(path));
            if (result?.notes == null || result.notes.Exists(n => n == null)) throw new IOException();
            result.imported ??= new List<string>();
            return result;
        }

        static void Write(string destination, Sheet data)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(destination));
            string pending = destination + ".tmp";
            File.WriteAllText(pending, JsonUtility.ToJson(data));
            if (File.Exists(destination)) File.Replace(pending, destination, null);
            else File.Move(pending, destination);
        }

        static string RecordingFile(string id) => NoteFile("recording/" + id);

        public static List<FilmMoment> ForMeeting(string id,float start,float end)
        {
            var copy=new List<FilmMoment>();
            foreach(var note in Read(RecordingFile(id)).notes)
                if(note.seconds>=start-.001f && note.seconds<=end+.001f)
                    copy.Add(new FilmMoment { seconds=note.seconds,text=note.text });
            return copy;
        }

        public static void MergeMeeting(string id,List<FilmMoment> notes)
        {
            if(notes==null || notes.Count==0)return;
            string path=RecordingFile(id);
            var sheet=Read(path);
            bool changed=false;
            foreach(var item in notes)
            {
                if(sheet.notes.Exists(n=>n.text==item.text && Mathf.Abs(n.seconds-item.seconds)<.001f))continue;
                sheet.notes.Add(new Note{seconds=item.seconds,text=item.text});changed=true;
            }
            if(!changed)return;
            sheet.notes.Sort((a,b)=>a.seconds.CompareTo(b.seconds));
            Write(path,sheet);
        }

        // Save notes even while the file is being copied. Adopt the backend's
        // stable video ID afterwards without dropping a draft or moving the clock.
        public void BindUpload(OriginalFilm film, string oldId)
        {
            string pending = RecordingFile(oldId);
            string destination = RecordingFile(film.Id);
            try
            {
                var merged = Read(destination);
                if (File.Exists(pending))
                {
                    var local = playback.Film == film ? sheet : Read(pending);
                    merged.notes.AddRange(local.notes);
                    merged.notes.Sort((a,b) => a.seconds.CompareTo(b.seconds));
                    Write(destination, merged);
                    File.Delete(pending);
                }
                if (playback.Film != film) return;
                file = destination;
                sheet = merged;
                Refresh();
            }
            catch (Exception) { if (playback.Film == film) title.text = "Notes kept with the local file."; }
        }

        void Load(PlayTimeline timeline)
        {
            file = null;
            sheet = new Sheet();
            page = 0;
            origin = 0;
            bool full = playback.Film != null;
            if (!full && timeline?.Play.IsFilm != true) return;
            original = full || (!timeline.Play.simulated && !timeline.Play.suggested && loader.CurrentSuggestedId == null);
            if (original)
            {
                var mapping = timeline?.Play.sourceVideo;
                string videoId = full ? playback.Film.Id : mapping?.videoId;
                string legacy = NoteFile(loader.CurrentEntry?.sourceId + "/" + loader.CurrentRecordedId);
                if (!full && !string.IsNullOrEmpty(videoId)) origin = mapping.Origin(timeline.SnapIndex, timeline.FrameRate);
                file = string.IsNullOrEmpty(videoId) ? legacy : RecordingFile(videoId);
                try
                {
                    sheet = Read(file);
                    // Older builds saved relative to the start of a tracking
                    // window. Preserve those files and import each exactly once.
                    if (!full && file != legacy && File.Exists(legacy) && !sheet.imported.Contains(loader.CurrentRecordedId))
                    {
                        foreach (var note in Read(legacy).notes)
                            sheet.notes.Add(new Note { seconds = note.seconds + origin, text = note.text });
                        sheet.notes.Sort((a,b) => a.seconds.CompareTo(b.seconds));
                        sheet.imported.Add(loader.CurrentRecordedId);
                        Write(file, sheet);
                    }
                }
                catch (Exception) { file = null; sheet = new Sheet(); }
            }
            counter.text = full ? "<b>ORIGINAL VIDEO</b>" : $"<b>CLIP  {loader.CurrentIndex+1} / {loader.Plays.Count}</b>";
            prev.interactable = next.interactable = full || loader.Plays.Count > 1;
            prev.GetComponentInChildren<TextMeshProUGUI>().text = full ? "−5 s" : "Previous";
            next.GetComponentInChildren<TextMeshProUGUI>().text = full ? "+5 s" : "Next clip";
            ResetEditor();
        }

        void Jump(int direction)
        {
            if (playback.Film != null) playback.SeekFrame(playback.CurrentFrame + direction * 5f * playback.FrameRate);
            else if (direction < 0) loader.Previous();
            else loader.Next();
        }

        void Update()
        {
            editor.interactable = save.interactable = file != null && playback.CanPlay;
        }

        void Begin()
        {
            if (file == null || !playback.CanPlay) return;
            playback.Scrub(playback.CurrentFrame);
            if (mark < 0) mark = playback.CurrentFrame / playback.FrameRate;
            Refresh();
        }

        void ResetEditor()
        {
            mark = -1;
            editing = null;
            editor.SetTextWithoutNotify("");
            editor.DeactivateInputField();
            if (EventSystem.current?.currentSelectedGameObject == editor.gameObject)
                EventSystem.current.SetSelectedGameObject(null);
            Refresh();
        }

        void Refresh()
        {
            moments.Clear();
            foreach (Note item in sheet.notes)
                if (playback.Film != null || (item.seconds >= origin - .001f && item.seconds <= origin + playback.Timeline.Duration + .001f))
                    moments.Add(item);
            var notes = moments;
            int last = Mathf.Max(0, (notes.Count - 1) / PageSize);
            page = Mathf.Clamp(page, 0, last);
            earlier.interactable = page > 0;
            later.interactable = page < last;
            editor.interactable = save.interactable = file != null && playback.CanPlay;
            saveText.text = editing == null ? "Save" : "Update";
            delete.gameObject.SetActive(editing != null);
            cancel.gameObject.SetActive(mark >= 0);
            title.text = mark < 0 ? "<b>COACH NOTES</b>    ·    Saved on this device" : $"<b>COACH NOTE</b>    /    {mark:0.00} s";
            hint.gameObject.SetActive(notes.Count == 0);
            hint.text = !original ? "Return to the original clip to review your notes." :
                file == null ? "Unable to read notes on this device." :
                "Save a coaching point here. Select a saved note to return to that moment.";
            for (int i = 0; i < PageSize; i++)
            {
                int idx = page * PageSize + i;
                cards[i].gameObject.SetActive(idx < notes.Count);
                if (idx >= notes.Count) continue;
                stamps[i].text = $"<b>{notes[idx].seconds - origin:0.00} s</b>";
                labels[i].text = notes[idx].text;
                cards[i].image.color = notes[idx] == editing ? new Color32(40,76,72,255) : new Color32(34,52,65,255);
            }
        }

        void Recall(int slot)
        {
            int index = page * PageSize + slot;
            if (index >= moments.Count || !playback.CanPlay) return;
            editing = moments[index];
            mark = editing.seconds - origin;
            playback.Scrub(mark * playback.FrameRate);
            editor.SetTextWithoutNotify(editing.text);
            Refresh();
        }

        void Save()
        {
            string value = editor.text.Trim();
            if (value.Length == 0 || mark < 0 || file == null) return;
            var item = new Note { seconds = origin + mark, text = value };
            var updated = new Sheet { notes = new List<Note>(sheet.notes), imported = sheet.imported };
            updated.notes.Remove(editing);
            updated.notes.Add(item);
            updated.notes.Sort((a,b) => a.seconds.CompareTo(b.seconds));
            Commit(updated, (updated.notes.IndexOf(item) - updated.notes.FindAll(n => n.seconds < origin - .001f).Count) / PageSize);
        }

        void Remove()
        {
            if (editing == null) return;
            var updated = new Sheet { notes = new List<Note>(sheet.notes), imported = sheet.imported };
            updated.notes.Remove(editing);
            Commit(updated, page);
        }

        void Commit(Sheet updated, int selectedPage)
        {
            try { Write(file, updated); }
            catch (Exception) { title.text = "Could not save this note."; return; }
            sheet = updated;
            page = selectedPage;
            ResetEditor();
        }

        void OnDestroy() { if (playback != null) playback.PlayChanged -= Load; }
    }
}
