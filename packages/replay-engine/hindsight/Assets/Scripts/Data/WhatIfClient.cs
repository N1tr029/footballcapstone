using System;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

namespace Hindsight.Data
{
    /// <summary>User choices use their own endpoint; they never replace a model review.</summary>
    public static class WhatIfClient
    {
        public static string Route(PlayLoader loader)
        {
            string id=loader.CurrentRecordedId;
            if(string.IsNullOrEmpty(id))throw new Exception("Choose an original play first.");
            if(loader.CurrentKind==PlayLoader.SourceKind.StreamingAssets)throw new Exception("Reconnect to analysis to explore what-ifs.");
            return loader.ApiBaseUrl+(id.StartsWith("example:")?"/video/examples/"+UnityWebRequest.EscapeURL(id.Substring(8)):
                loader.CurrentKind==PlayLoader.SourceKind.Video?"/video/clips/"+UnityWebRequest.EscapeURL(id):"/plays/"+UnityWebRequest.EscapeURL(id))+"/what-if";
        }

        public static async Awaitable<ScenarioOptions> Options(string route)
        {
            using var request=UnityWebRequest.Get(route+"/options");
            await request.SendWebRequest();Check(request);
            return JsonUtility.FromJson<ScenarioOptions>(request.downloadHandler.text);
        }

        public static async Awaitable<PlayData> Create(string route,string kind,long playerId,string direction,string clipName)
        {
            var body=new Choice {kind=kind,playerNflId=playerId,direction=direction};
            using var request=new UnityWebRequest(route,"POST");
            request.uploadHandler=new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(body)));
            request.downloadHandler=new DownloadHandlerBuffer();request.SetRequestHeader("Content-Type","application/json");
            await request.SendWebRequest();Check(request);
            var play=JsonUtility.FromJson<PlayData>(request.downloadHandler.text);
            if (!string.IsNullOrEmpty(clipName)) play.RestoreSourceOrientation();
            play.clipName=clipName;return play;
        }

        static void Check(UnityWebRequest request)
        {
            if(request.result==UnityWebRequest.Result.Success)return;
            string detail=null;
            try {detail=JsonUtility.FromJson<Error>(request.downloadHandler.text)?.detail;}catch(ArgumentException){}
            throw new Exception(detail??"Could not create this what-if. Reconnect to analysis and try again.");
        }
        [Serializable] class Choice {public string kind,direction;public long playerNflId;}
        [Serializable] class Error {public string detail;}
    }
}
