using System;
using System.IO;
using TMPro;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace Hindsight.EditorTools
{
    /// <summary>Reproducible setup/build entry points used by scripts/build_demo.sh.</summary>
    public static class DemoBuild
    {
        const string Scene = "Assets/Scenes/Hindsight.unity";

        [MenuItem("Hindsight/Prepare Demo")]
        public static void Prepare() => TryPrepare();

        static bool TryPrepare()
        {
            if (!Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return false;
            if (Resources.Load<TMP_Settings>("TMP Settings") == null)
            {
                var package = UnityEditor.PackageManager.PackageInfo.FindForAssetPath("Packages/com.unity.ugui");
                string essentials = Path.Combine(package.resolvedPath, "Package Resources/TMP Essential Resources.unitypackage");
                if (!File.Exists(essentials)) throw new FileNotFoundException("TMP essential resources package is missing", essentials);
                AssetDatabase.ImportPackage(essentials, false);
                AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            }
            if (Resources.Load<TMP_Settings>("TMP Settings") == null)
                throw new Exception("TMP resource import did not complete. Re-run Prepare Demo after import.");

            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            HindsightSetup.SetupScene();
            if (UnityEngine.Object.FindAnyObjectByType<HindsightApp>() == null)
                throw new Exception("Hindsight scene setup failed; inspect the editor log.");
            EditorSceneManager.SaveScene(UnityEngine.SceneManagement.SceneManager.GetActiveScene(), Scene);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(Scene, true) };
            PlayerSettings.companyName = "Hindsight";
            PlayerSettings.productName = "Hindsight";
            PlayerSettings.bundleVersion = "0.2.0";
            PlayerSettings.SetApplicationIdentifier(BuildTargetGroup.Standalone,"edu.hindsight.review");
            PlayerSettings.resizableWindow = true;
            PlayerSettings.runInBackground = true;
            PlayerSettings.defaultScreenWidth = 1600;
            PlayerSettings.defaultScreenHeight = 1000;
            PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
            AssetDatabase.SaveAssets();
            Debug.Log("[Hindsight] Demo scene prepared.");
            return true;
        }

        public static void BuildMac()
        {
            if (!TryPrepare()) return;
            DemoVerify.Run();
            string pluginPath = "Assets/Plugins/macOS/HindsightFilePicker.bundle";
            var importer = AssetImporter.GetAtPath(pluginPath) as PluginImporter;
            if (importer == null) throw new Exception("Build the native file picker first (scripts/build_demo.sh).");
            importer.SetCompatibleWithAnyPlatform(false);
            importer.SetCompatibleWithEditor(false);
            importer.SetCompatibleWithPlatform(BuildTarget.StandaloneOSX, true);
            importer.SaveAndReimport();
            string output = Environment.GetEnvironmentVariable("HINDSIGHT_BUILD_PATH");
            if (string.IsNullOrEmpty(output)) output = "Builds/Hindsight.app";
            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = new[] { Scene }, locationPathName = output,
                target = BuildTarget.StandaloneOSX, options = BuildOptions.None,
                extraScriptingDefines = Environment.GetEnvironmentVariable("HINDSIGHT_TEST_MEETINGS") == "1"
                    ? new[] { "HINDSIGHT_TEST_MEETINGS" } : Array.Empty<string>(),
            });
            if (report.summary.result != BuildResult.Succeeded)
                throw new Exception($"Hindsight build failed: {report.summary.result}, {report.summary.totalErrors} errors.");
            Debug.Log($"[Hindsight] Built {output}");
        }
        public static void BuildWindows()
        {
            if(!TryPrepare())return;
            DemoVerify.Run();
            string output=Environment.GetEnvironmentVariable("HINDSIGHT_BUILD_PATH")??"Builds/Windows/Hindsight.exe";
            var report=BuildPipeline.BuildPlayer(new BuildPlayerOptions{scenes=new[]{Scene},locationPathName=output,
                target=BuildTarget.StandaloneWindows64,options=BuildOptions.None});
            if(report.summary.result!=BuildResult.Succeeded)throw new Exception("Windows build failed: "+report.summary.result);
            Debug.Log("[Hindsight] Built Windows player "+output);
        }

    }
}
