plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "xike.launcher"
    compileSdk = 35
    defaultConfig {
        applicationId = "xike.launcher"
        minSdk = 26
        targetSdk = 35
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.1"
    }
    // Khoá ký cố định (từ secret LAUNCHER_KEYSTORE_B64 của repo) để các bản sau cài đè được.
    // Chưa có secret thì dùng khoá debug như trước.
    val ks = System.getenv("LAUNCHER_KEYSTORE")?.let { file(it) }?.takeIf { it.exists() && it.length() > 0 }
    signingConfigs {
        if (ks != null) create("xike") {
            storeFile = ks
            storePassword = "xikelauncher"
            keyAlias = "xike"
            keyPassword = "xikelauncher"
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("xike") ?: signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    lint { checkReleaseBuilds = false; abortOnError = false }
}
