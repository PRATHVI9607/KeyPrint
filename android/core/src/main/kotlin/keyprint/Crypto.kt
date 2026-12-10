package keyprint

import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.AlgorithmParameters
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.PublicKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** Primitives matching keyprint/crypto.py byte for byte. JDK only. */
object Crypto {
    const val MAX_CHUNK = 1 shl 20

    private val P = BigInteger("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff", 16)
    private val B = BigInteger("5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b", 16)
    private val spec: ECParameterSpec = AlgorithmParameters.getInstance("EC")
        .also { it.init(ECGenParameterSpec("secp256r1")) }.getParameterSpec(ECParameterSpec::class.java)

    fun sha256(b: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(b)

    /** HKDF-SHA256, salt=None (32 zero bytes), like Python's cryptography HKDF. */
    fun hkdf(ikm: ByteArray, info: ByteArray, n: Int = 32): ByteArray {
        fun mac(k: ByteArray, d: ByteArray) = Mac.getInstance("HmacSHA256").run { init(SecretKeySpec(k, "HmacSHA256")); doFinal(d) }
        val prk = mac(ByteArray(32), ikm)
        val out = ByteArrayOutputStream()
        var t = ByteArray(0)
        var c = 1
        while (out.size() < n) { t = mac(prk, t + info + byteArrayOf(c++.toByte())); out.write(t) }
        return out.toByteArray().copyOf(n)
    }

    /** X9.62 uncompressed P-256 point, validated on-curve (rejects invalid-curve inputs). */
    fun loadPub(b: ByteArray): PublicKey {
        if (b.size != 65 || b[0] != 4.toByte()) throw GateError("parse", "bad EC point")
        val x = BigInteger(1, b.copyOfRange(1, 33)); val y = BigInteger(1, b.copyOfRange(33, 65))
        if (x >= P || y >= P || y.pow(2).mod(P) != (x.pow(3) - x * BigInteger.valueOf(3) + B).mod(P))
            throw GateError("parse", "point not on curve")
        return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(ECPoint(x, y), spec))
    }

    fun verifySig(pub: ByteArray, data: ByteArray, sig: ByteArray): Boolean = try {
        require(sig.size == 64)
        fun der(v: ByteArray) = BigInteger(1, v).toByteArray().let { byteArrayOf(2, it.size.toByte()) + it }
        val body = der(sig.copyOfRange(0, 32)) + der(sig.copyOfRange(32, 64))
        Signature.getInstance("SHA256withECDSA").run {
            initVerify(loadPub(pub)); update(data); verify(byteArrayOf(0x30, body.size.toByte()) + body)
        }
    } catch (e: Exception) { false }

    fun gcmOpen(key: ByteArray, nonce: ByteArray, ct: ByteArray, aad: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
            updateAAD(aad); doFinal(ct)
        }

    /** crypto.unwrap: nonce(12) || ct. */
    fun unwrap(key: ByteArray, blob: ByteArray, aad: ByteArray): ByteArray {
        if (blob.size < 28) throw GateError("segment", "blob too short")
        return gcmOpen(key, blob.copyOfRange(0, 12), blob.copyOfRange(12, blob.size), aad)
    }

    /** STREAM AEAD: nonce = prefix(7) || u32 index || last-flag. Truncation, reorder, splice all fail. */
    fun streamOpen(key: ByteArray, aad: ByteArray, blob: ByteArray, chunk: Int): ByteArray {
        if (chunk !in 1..MAX_CHUNK || blob.size < 7 + 16) throw GateError("container", "bad stream")
        val prefix = blob.copyOfRange(0, 7)
        val step = chunk + 16
        val n = (blob.size - 7 + step - 1) / step
        val out = ByteArrayOutputStream(blob.size)
        for (i in 0 until n) {
            val nonce = prefix + u32(i) + byteArrayOf(if (i == n - 1) 1 else 0)
            out.write(gcmOpen(key, nonce, blob.copyOfRange(7 + i * step, minOf(blob.size, 7 + (i + 1) * step)), aad))
        }
        return out.toByteArray()
    }

    fun capsuleOpen(ecdh: (PublicKey) -> ByteArray, blob: ByteArray, aad: ByteArray, binding: ByteArray): ByteArray {
        if (blob.size < 65 + 12 + 16 + 4) throw GateError("capsule", "capsule too short")
        val ek = blob.copyOfRange(0, 65)
        val key = hkdf(ecdh(loadPub(ek)) + binding, "KP1/capsule".toByteArray() + ek + aad)
        val body = gcmOpen(key, blob.copyOfRange(65, 77), blob.copyOfRange(77, blob.size), aad)
        val n = be32(body, 0)
        if (n < 0 || n > body.size - 4) throw GateError("capsule", "bad capsule length")
        return body.copyOfRange(4, 4 + n)
    }

    /** RFC 6962 Merkle tree hash. */
    fun merkleRoot(leaves: List<ByteArray>): ByteArray {
        fun mth(x: List<ByteArray>): ByteArray {
            if (x.isEmpty()) return sha256(ByteArray(0))
            if (x.size == 1) return sha256(byteArrayOf(0) + x[0])
            var k = 1
            while (k * 2 < x.size) k *= 2
            return sha256(byteArrayOf(1) + mth(x.subList(0, k)) + mth(x.subList(k, x.size)))
        }
        return mth(leaves)
    }

    fun u32(i: Int) = byteArrayOf((i ushr 24).toByte(), (i ushr 16).toByte(), (i ushr 8).toByte(), i.toByte())
    fun be32(b: ByteArray, o: Int): Int = ((b[o].toInt() and 255) shl 24) or ((b[o + 1].toInt() and 255) shl 16) or
        ((b[o + 2].toInt() and 255) shl 8) or (b[o + 3].toInt() and 255)
}
