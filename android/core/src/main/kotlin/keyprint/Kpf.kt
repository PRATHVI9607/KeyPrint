package keyprint

import java.security.PublicKey
import java.util.Base64

class Opened(val stream: ByteArray, val fps: Int, val w: Int, val h: Int, val segments: Int)

/** Receiver-side KPF1 open, mirroring keyprint/receiver.py. Face gating is the device key's job (see :app). */
object Kpf {
    private const val MAX_HEADER = 1 shl 16
    private const val MAX_CAPSULES = 4096
    private const val MAX_SEGMENTS = 1 shl 20
    private val MAGIC = "KPF1".toByteArray()
    private val END = "KPE1".toByteArray()
    private const val ENTRY_OVERHEAD = 16 + 64 + 4

    private fun hex(s: String): ByteArray {
        if (s.length % 2 != 0) throw GateError("parse", "bad hex")
        return ByteArray(s.length / 2) { (s.substring(2 * it, 2 * it + 2).toIntOrNull(16) ?: throw GateError("parse", "bad hex")).toByte() }
    }
    private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
    private fun b64(s: String) = Base64.getDecoder().decode(s)
    private fun str(m: Map<String, Any?>, k: String) = m[k] as? String ?: throw GateError("parse", "missing $k")
    private fun u64(b: ByteArray, o: Int): Long =
        (0 until 8).fold(0L) { a, i -> (a shl 8) or (b[o + i].toLong() and 255) }.also { if (it < 0) throw GateError("container", "length overflow") }

    class Capsule(val tag: ByteArray, val sig: ByteArray, val blob: ByteArray)
    class Parsed(val header: Map<String, Any?>, val body: ByteArray, val caps: List<Capsule>)

    fun parse(d: ByteArray): Parsed {
        val size = d.size
        if (size < 32 || !d.copyOfRange(0, 4).contentEquals(MAGIC) || !d.copyOfRange(size - 4, size).contentEquals(END))
            throw GateError("container", "not a KPF1 file or trailer damaged")
        val hlen = Crypto.be32(d, 4).toLong() and 0xffffffffL
        if (hlen > MAX_HEADER || hlen > size - 32) throw GateError("container", "header length exceeds file")
        val header = Json.obj(d.copyOfRange(8, 8 + hlen.toInt()))
        val o = 8 + hlen.toInt()
        if (o + 8 > size - 16) throw GateError("container", "lengths do not add up")
        val blen = u64(d, o)
        val end = size - 16
        val toff = u64(d, size - 12)
        val count = Crypto.be32(d, size - 16).toLong() and 0xffffffffL
        if (blen > end - o - 8 || toff != o + 8 + blen || count > MAX_CAPSULES || count > (end - toff) / ENTRY_OVERHEAD)
            throw GateError("container", "lengths do not add up")
        val body = d.copyOfRange(o + 8, o + 8 + blen.toInt())
        val caps = ArrayList<Capsule>()
        var p = toff.toInt()
        repeat(count.toInt()) {
            if (p + ENTRY_OVERHEAD > end) throw GateError("container", "capsule table truncated")
            val n = Crypto.be32(d, p + 80).toLong() and 0xffffffffL
            if (n > end - p - ENTRY_OVERHEAD) throw GateError("container", "capsule length exceeds file")
            caps.add(Capsule(d.copyOfRange(p, p + 16), d.copyOfRange(p + 16, p + 80), d.copyOfRange(p + 84, p + 84 + n.toInt())))
            p += ENTRY_OVERHEAD + n.toInt()
        }
        if (p != end) throw GateError("container", "trailing bytes after capsule table")
        return Parsed(header, body, caps)
    }

    /**
     * @param ecdh private-key agreement with a validated peer point; on Android this is the Keystore KeyAgreement
     *   (called twice: sender static key, then the capsule's ephemeral key).
     * @param now unix seconds
     */
    fun open(file: ByteArray, number: String, pinSign: ByteArray, pinDh: ByteArray, now: Long, ecdh: (PublicKey) -> ByteArray): Opened =
        try {
            run(file, number.filter { it.isDigit() || it == '+' }, pinSign, pinDh, now, ecdh)
        } catch (e: GateError) {
            throw e
        } catch (e: Throwable) { // incl. StackOverflow/OOM from hostile input, crypto exceptions
            throw GateError("parse", "malformed file: ${e.javaClass.simpleName}")
        }

    private fun run(file: ByteArray, number: String, pinSign: ByteArray, pinDh: ByteArray, now: Long, ecdh: (PublicKey) -> ByteArray): Opened {
        val (header, body, caps) = parse(file).let { Triple(it.header, it.body, it.caps) }
        val signPub = b64(str(header, "sender_sign_pub")); val dhPub = b64(str(header, "sender_dh_pub"))
        if (!signPub.contentEquals(pinSign) || !dhPub.contentEquals(pinDh)) throw GateError("sender", "file was not made by the pinned sender")
        val canon = Json.canon(header - "sig")
        if (!Crypto.verifySig(signPub, "KP1/hdr".toByteArray() + canon, hex(str(header, "sig")))) throw GateError("header-signature", "header signature invalid")
        val vid = hex(str(header, "video_id"))
        val static = ecdh(Crypto.loadPub(dhPub))
        val tag = Crypto.hkdf(static, "KP1/tag".toByteArray() + vid, 16)
        val mine = caps.firstOrNull { it.tag.contentEquals(tag) } ?: throw GateError("capsule", "no capsule for this device")
        val capMsg = "KP1/cap".toByteArray() + Crypto.sha256(canon) + hex(str(header, "copy_id")) + tag + mine.blob
        if (!Crypto.verifySig(signPub, capMsg, mine.sig)) throw GateError("capsule-signature", "capsule not signed by the sender")
        val binding = Crypto.hkdf(static, "KP1/contact".toByteArray() + number.toByteArray() + vid)
        val plain = try { Json.obj(Crypto.capsuleOpen(ecdh, mine.blob, vid, binding)) }
        catch (e: Exception) { throw GateError("contact+hardware", "capsule did not open: wrong device key or wrong phone number") }
        val notAfter = (plain["not_after"] as? Number)?.toDouble() ?: throw GateError("parse", "missing not_after")
        if (now > notAfter) throw GateError("expiry", "capsule expired")
        val ck = hex(str(plain, "ck"))
        val chunk = (header["chunk"] as? Long)?.toInt() ?: throw GateError("parse", "missing chunk")
        val inner = try { Crypto.streamOpen(ck, vid, body, chunk) }
        catch (e: Exception) { throw GateError("container", "container failed authentication (tampered or truncated)") }
        if (inner.size < 4) throw GateError("container", "inner too short")
        val ml = Crypto.be32(inner, 0).toLong() and 0xffffffffL
        if (ml > inner.size - 4) throw GateError("container", "manifest length exceeds container")
        val man = Json.obj(inner.copyOfRange(4, 4 + ml.toInt()))
        val sizes = man["sizes"] as? List<*> ?: throw GateError("parse", "missing sizes")
        if (sizes.size > MAX_SEGMENTS) throw GateError("parse", "too many segments")
        var off = 4 + ml.toInt()
        val blobs = sizes.map {
            val n = (it as? Long) ?: throw GateError("parse", "bad size")
            if (n < 0 || n > inner.size - off) throw GateError("container", "segment size exceeds container")
            inner.copyOfRange(off, off + n.toInt()).also { _ -> off += n.toInt() }
        }
        if (hex(Crypto.merkleRoot(blobs)) != str(header, "merkle_root")) throw GateError("integrity", "segment list does not match the signed root")
        val out = java.io.ByteArrayOutputStream()
        blobs.forEachIndexed { i, b ->
            try { out.write(Crypto.unwrap(Crypto.hkdf(ck, "KP1/seg".toByteArray() + vid + Crypto.u32(i), 16), b, vid + Crypto.u32(i))) }
            catch (e: Exception) { throw GateError("segment", "segment $i failed authentication") }
        }
        fun int(k: String) = (man[k] as? Long)?.toInt() ?: throw GateError("parse", "missing $k")
        return Opened(out.toByteArray(), int("fps"), int("w"), int("h"), int("n"))
    }
}
