package keyprint.app

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.PublicKey
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import javax.crypto.KeyAgreement

/**
 * EC P-256 key that lives in StrongBox (else TEE) and is unusable without a fresh strong-biometric auth.
 * The ECDH that opens the capsule runs inside the secure hardware, so a patched app cannot skip the face check:
 * without the user's biometric the keystore refuses the KeyAgreement.
 */
object DeviceKey {
    private const val ALIAS = "kp_dh"
    /** Seconds a biometric auth keeps the key usable. 0 (per-use) needs a BiometricPrompt.CryptoObject, which has no KeyAgreement variant. */
    const val AUTH_WINDOW_S = 10

    val supported get() = Build.VERSION.SDK_INT >= 31 // KeyProperties.PURPOSE_AGREE_KEY

    private fun ks() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun generate(strongBox: Boolean) {
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_AGREE_KEY)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setUserAuthenticationRequired(true)
            .setUserAuthenticationParameters(AUTH_WINDOW_S, KeyProperties.AUTH_BIOMETRIC_STRONG)
            .setInvalidatedByBiometricEnrollment(true)
            .setIsStrongBoxBacked(strongBox)
            .build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").run { initialize(spec); generateKeyPair() }
    }

    private fun key(): PrivateKey {
        val k = ks()
        if (!k.containsAlias(ALIAS)) {
            try { generate(true) } catch (e: StrongBoxUnavailableException) { generate(false) }
        }
        return k.getKey(ALIAS, null) as PrivateKey
    }

    /** X9.62 uncompressed point: what the sender pins and what the short code is computed over. */
    fun publicBytes(): ByteArray {
        key()
        val w = (ks().getCertificate(ALIAS).publicKey as ECPublicKey).w
        fun f(v: java.math.BigInteger) = v.toByteArray().let { it.copyOfRange(maxOf(0, it.size - 32), it.size) }.let { ByteArray(32 - it.size) + it }
        return byteArrayOf(4) + f(w.affineX) + f(w.affineY)
    }

    /** Throws UserNotAuthenticatedException unless a strong biometric succeeded within [AUTH_WINDOW_S]. */
    fun ecdh(peer: PublicKey): ByteArray =
        KeyAgreement.getInstance("ECDH", "AndroidKeyStore").run { init(key()); doPhase(peer, true); generateSecret() }
}
