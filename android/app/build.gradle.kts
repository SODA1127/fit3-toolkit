plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

// The Python of the toolkit is NOT copied into the repository twice: this task gathers the few stdlib-only modules the app needs from src/ at build time.
val repoSrc = rootProject.layout.projectDirectory.dir("../src")
val stage = tasks.register<Sync>("stageToolkitPython") {
    from(repoSrc.dir("device")) { include("f3_link.py", "f3_flash.py", "f3x_install.py", "f3_pull.py", "f3_stock.py", "chatfile.py", "chat_sync.py", "docsfile.py", "docs_sync.py", "pdfimages.py") }
    from(repoSrc.dir("f3x")) { include("f3x.py") }
    from(repoSrc.dir("firmware")) { include("validate_fwd.py", "build_package.py", "fwd.py") }
    from(repoSrc.dir("assets")) { include("lvlang.py", "lvres.py", "lvfont.py") }
    into(layout.buildDirectory.dir("toolkit-python"))
}
tasks.configureEach { if (name.contains("PythonSources")) dependsOn(stage) }

// Our loader in a few variants, the icon and the example apps, built from src/ on this machine (needs arm-none-eabi-gcc, numpy, Pillow, Roboto, a Korean font such as Noto Sans CJK KR). Nothing of Samsung's. `-PskipVariants` builds an APK
// without them: the wizard cannot build a package then, and only a ready package can be uploaded (Debug tab).
val variantsDir = layout.buildDirectory.dir("variants")
val makeVariants = tasks.register<Exec>("makeVariants") {
    val tool = rootProject.layout.projectDirectory.file("tools/make_variants.py").asFile
    inputs.file(tool); inputs.dir(repoSrc.dir("watch")); inputs.dir(repoSrc.dir("assets")); inputs.dir(repoSrc.dir("firmware")); inputs.dir(repoSrc.dir("f3x")); inputs.file(repoSrc.file("build_firmware.py"))
    outputs.dir(variantsDir)
    commandLine("python3", "-I", tool.absolutePath, variantsDir.get().asFile.absolutePath)
}
if (!providers.gradleProperty("skipVariants").isPresent) {
    android.sourceSets.getByName("main").assets.srcDir(variantsDir)
    tasks.configureEach { if ((name.startsWith("merge") && name.endsWith("Assets")) || name.contains("lint", ignoreCase = true)) dependsOn(makeVariants) }
}

android {
    namespace = "dev.fit3.toolkit"
    compileSdk = 35
    defaultConfig {
        applicationId = "dev.fit3.toolkit"
        minSdk = 26
        targetSdk = 35
        // CI sets these: a rising versionCode (the run number) is what lets a phone accept an update; the name comes from the tag vX.Y.Z.
        versionCode = System.getenv("GITHUB_RUN_NUMBER")?.toIntOrNull() ?: 1
        versionName = System.getenv("F3_VERSION_NAME")?.takeIf { it.isNotBlank() } ?: "0.1"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    // Release signing: only when the keystore is given (CI secrets or a local env); without it assembleRelease yields an unsigned APK and the build still passes.
    val keystorePath = System.getenv("F3_KEYSTORE")?.takeIf { it.isNotBlank() && file(it).exists() }
    if (keystorePath != null) {
        signingConfigs.create("release") {
            storeFile = file(keystorePath)
            storePassword = System.getenv("F3_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("F3_KEY_ALIAS")
            keyPassword = System.getenv("F3_KEY_PASSWORD")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystorePath != null) signingConfig = signingConfigs.getByName("release")
        }
    }
}

chaquopy {
    sourceSets { getByName("main") { srcDir(layout.buildDirectory.dir("toolkit-python")) } }
    defaultConfig {
        version = "3.12"
        buildPython(providers.gradleProperty("buildPython").getOrElse("python3.12"))   // a Python 3.8-3.13 on the build machine
        pip { install("pypdf==5.4.0") }                                                  // pure Python: the images of a PDF (src/device/pdfimages.py)
    }
}

dependencies {
    val bom = platform("androidx.compose:compose-bom:2024.10.01")
    implementation(bom)
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
