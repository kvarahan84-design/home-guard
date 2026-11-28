plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "com.bandwatcher.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.bandwatcher.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1"
        // Chaquopy's Python 3.12 supports 64-bit devices only.
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }

    buildFeatures { compose = true }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        pip {
            // Newest versions with ready-made Android builds in Chaquopy's repository.
            // Newer aiohttp/yarl need a package that has no Android build there.
            install("aiohttp==3.9.1")
            install("yarl==1.9.3")
            install("multidict==6.0.4")
            install("frozenlist==1.4.0")
            install("cryptography==42.0.8")
            install("tzdata") // Android gives Python no time zone database
            install("python-kasa==0.12.0") // the version tested against the real plugs
        }
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.core:core-ktx:1.15.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303") // Android's JSON classes are stubs on a PC
}
