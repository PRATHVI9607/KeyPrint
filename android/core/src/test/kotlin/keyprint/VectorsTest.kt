package keyprint

import java.io.File
import java.security.KeyFactory
import java.security.PrivateKey
import java.security.PublicKey
import java.security.spec.PKCS8EncodedKeySpec
import java.util.Base64
import javax.crypto.KeyAgreement
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/** Vectors are produced by tools/make_vectors.py using the Python reference implementation. */
class VectorsTest {
    private val dir = File(javaClass.getResource("/vectors/valid.kpf")!!.toURI()).parentFile
    private fun f(n: String) = File(dir, n).readBytes()
    private val meta = Json.obj(f("vector.json"))
    private val pinSign = Base64.getDecoder().decode(meta["sender_sign_pub"] as String)
    private val pinDh = Base64.getDecoder().decode(meta["sender_dh_pub"] as String)
    private val now = meta["now"] as Long
    private val number = meta["number"] as String

    private fun key(n: String): PrivateKey = KeyFactory.getInstance("EC").generatePrivate(PKCS8EncodedKeySpec(f(n)))
    private fun ecdh(k: PrivateKey): (PublicKey) -> ByteArray = { p ->
        KeyAgreement.getInstance("ECDH").run { init(k); doPhase(p, true); generateSecret() }
    }
    private fun open(n: String, num: String = number, t: Long = now, k: String = "receiver.pk8") =
        Kpf.open(f(n), num, pinSign, pinDh, t, ecdh(key(k)))

    @Test fun validOpensByteIdentical() {
        val o = open("valid.kpf")
        assertContentEquals(f("expected_plain.bin"), o.stream)
        assertEquals(meta["plain_sha256"], Crypto.sha256(o.stream).joinToString("") { "%02x".format(it) })
        assertEquals(4, o.segments); assertEquals(30, o.fps)
    }

    @Test fun everyTamperedVariantIsRejected() {
        val bad = dir.listFiles()!!.map { it.name }.filter { it.endsWith(".kpf") && it != "valid.kpf" }
        assertTrue(bad.size >= 10, "vectors missing: $bad")
        for (n in bad) assertFailsWith<GateError>(n) { open(n) }
    }

    @Test fun gatesFireInOrder() {
        fun gate(n: String) = assertFailsWith<GateError>(n) { open(n) }.gate
        assertEquals("sender", gate("unpinned_sender.kpf"))
        assertEquals("header-signature", gate("bad_header_sig.kpf"))
        assertEquals("capsule-signature", gate("bad_capsule_sig.kpf"))
        assertEquals("capsule-signature", gate("bad_capsule_blob.kpf"))
        assertEquals("container", gate("body_drop_last_chunk.kpf"))
        assertEquals("container", gate("body_swap_chunks.kpf"))
        assertEquals("integrity", gate("bad_merkle.kpf"))
    }

    @Test fun wrongPolicyInputsRejected() {
        assertEquals("expiry", assertFailsWith<GateError> { open("valid.kpf", t = now + 10 * 86400) }.gate)
        assertEquals("contact+hardware", assertFailsWith<GateError> { open("valid.kpf", num = "+15550000000") }.gate)
        assertEquals("capsule", assertFailsWith<GateError> { open("valid.kpf", k = "wrong_receiver.pk8") }.gate)
    }

    @Test fun randomGarbageOnlyGateError() {
        val r = java.util.Random(1)
        val v = f("valid.kpf")
        repeat(300) {
            val d = v.copyOf(); repeat(1 + r.nextInt(4)) { d[r.nextInt(d.size)] = r.nextInt().toByte() }
            val e = runCatching { Kpf.open(d, number, pinSign, pinDh, now, ecdh(key("receiver.pk8"))) }.exceptionOrNull()
            assertTrue(e == null || e is GateError)
        }
    }
}
