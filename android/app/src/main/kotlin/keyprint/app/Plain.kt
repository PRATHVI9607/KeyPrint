package keyprint.app

/** Decrypted video bytes, memory only. Cleared when the player closes. */
object Plain {
    @Volatile var bytes: ByteArray? = null
    fun clear() { bytes?.fill(0); bytes = null }
}
