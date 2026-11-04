plugins {
    id("com.android.library")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.ustas.words.localserver"
    compileSdk = 36

    defaultConfig {
        minSdk = 24
        consumerProguardFiles("consumer-rules.pro")
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

chaquopy {
    defaultConfig {
        version = "3.10"
        buildPython("python3")
        pip {
            install("-r", project.file("requirements.txt").path)
        }
    }
    sourceSets {
        getByName("main") {
            srcDir(rootProject.file("server"))
            exclude("tests/**", "Dockerfile", "*.md", "*.sh", "*.txt", "*.yml", "Makefile")
        }
    }
}
