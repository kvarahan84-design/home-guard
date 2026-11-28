package com.bandwatcher.app

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Credentials(val email: String, val password: String) {
    override fun toString() = "Credentials(hidden)"
}

/** TP-Link sign-in, encrypted with a key held by Android's Keystore on this device. */
class AccountStore(context: Context) {
    private val preferences = context.getSharedPreferences("account", Context.MODE_PRIVATE)

    fun load(): Credentials? {
        val data = preferences.getString("data", null) ?: return null
        val iv = preferences.getString("iv", null) ?: return null
        return runCatching {
            val cipher = Cipher.getInstance(TRANSFORM)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, decode(iv)))
            val json = JSONObject(String(cipher.doFinal(decode(data)), Charsets.UTF_8))
            Credentials(json.getString("email"), json.getString("password"))
        }.getOrNull()
    }

    fun save(credentials: Credentials) {
        val cipher = Cipher.getInstance(TRANSFORM)
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val plain = JSONObject()
            .put("email", credentials.email)
            .put("password", credentials.password)
            .toString()
        preferences.edit()
            .putString("data", encode(cipher.doFinal(plain.toByteArray(Charsets.UTF_8))))
            .putString("iv", encode(cipher.iv))
            .apply()
    }

    fun clear() {
        preferences.edit().clear().apply()
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as SecretKey?)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    private fun encode(bytes: ByteArray) = Base64.encodeToString(bytes, Base64.NO_WRAP)
    private fun decode(text: String) = Base64.decode(text, Base64.NO_WRAP)

    private companion object {
        const val ALIAS = "tplink-sign-in"
        const val TRANSFORM = "AES/GCM/NoPadding"
    }
}
