package keyprint

/** Minimal bounded JSON reader + Python-compatible canonical writer (sort_keys, compact, ensure_ascii). */
internal object Json {
    private const val MAX_DEPTH = 8

    fun parse(b: ByteArray): Any? {
        val p = Parser(String(b, Charsets.UTF_8))
        val v = p.value(0)
        p.ws()
        if (p.i != p.s.length) throw GateError("parse", "trailing json")
        return v
    }

    @Suppress("UNCHECKED_CAST")
    fun obj(b: ByteArray): Map<String, Any?> =
        parse(b) as? Map<String, Any?> ?: throw GateError("parse", "json is not an object")

    /** Header values must be string/int/bool; anything else cannot be canonicalised identically to Python. */
    fun canon(m: Map<String, Any?>): ByteArray {
        val sb = StringBuilder("{")
        m.keys.sorted().forEachIndexed { n, k ->
            if (n > 0) sb.append(',')
            str(sb, k).append(':')
            when (val v = m[k]) {
                is String -> str(sb, v)
                is Long, is Boolean -> sb.append(v)
                else -> throw GateError("container", "unsupported header value for $k")
            }
        }
        return sb.append('}').toString().toByteArray(Charsets.US_ASCII)
    }

    private fun str(sb: StringBuilder, s: String): StringBuilder {
        sb.append('"')
        for (c in s) when {
            c == '"' -> sb.append("\\\"")
            c == '\\' -> sb.append("\\\\")
            c == '\n' -> sb.append("\\n")
            c == '\r' -> sb.append("\\r")
            c == '\t' -> sb.append("\\t")
            c == '\b' -> sb.append("\\b")
            c == '\u000c' -> sb.append("\\f")
            c < ' ' || c.code > 126 -> sb.append("\\u%04x".format(c.code))
            else -> sb.append(c)
        }
        return sb.append('"')
    }

    private class Parser(val s: String) {
        var i = 0
        fun ws() { while (i < s.length && s[i] in " \t\r\n") i++ }
        fun bad(): Nothing = throw GateError("parse", "bad json at $i")
        fun value(d: Int): Any? {
            if (d > MAX_DEPTH) bad()
            ws()
            if (i >= s.length) bad()
            return when (s[i]) {
                '{' -> {
                    i++
                    val m = LinkedHashMap<String, Any?>()
                    ws()
                    if (peek('}')) return m
                    while (true) {
                        ws(); if (i >= s.length || s[i] != '"') bad()
                        val k = string(); ws()
                        if (i >= s.length || s[i] != ':') bad()
                        i++; m[k] = value(d + 1); ws()
                        if (peek('}')) return m
                        if (i >= s.length || s[i] != ',') bad()
                        i++
                    }
                    @Suppress("UNREACHABLE_CODE") m
                }
                '[' -> {
                    i++
                    val l = ArrayList<Any?>()
                    ws()
                    if (peek(']')) return l
                    while (true) {
                        l.add(value(d + 1)); ws()
                        if (peek(']')) return l
                        if (i >= s.length || s[i] != ',') bad()
                        i++
                    }
                    @Suppress("UNREACHABLE_CODE") l
                }
                '"' -> string()
                't' -> lit("true", true)
                'f' -> lit("false", false)
                'n' -> lit("null", null)
                else -> number()
            }
        }
        fun peek(c: Char): Boolean { if (i < s.length && s[i] == c) { i++; return true }; return false }
        fun lit(w: String, v: Any?): Any? { if (!s.startsWith(w, i)) bad(); i += w.length; return v }
        fun number(): Any {
            val st = i
            while (i < s.length && s[i] in "+-0123456789.eE") i++
            val t = s.substring(st, i)
            return t.toLongOrNull() ?: t.toDoubleOrNull()?.takeIf { it.isFinite() } ?: bad()
        }
        fun string(): String {
            i++
            val sb = StringBuilder()
            while (true) {
                if (i >= s.length) bad()
                val c = s[i++]
                when {
                    c == '"' -> return sb.toString()
                    c == '\\' -> {
                        if (i >= s.length) bad()
                        when (val e = s[i++]) {
                            '"', '\\', '/' -> sb.append(e)
                            'n' -> sb.append('\n'); 'r' -> sb.append('\r'); 't' -> sb.append('\t')
                            'b' -> sb.append('\b'); 'f' -> sb.append('\u000c')
                            'u' -> {
                                if (i + 4 > s.length) bad()
                                sb.append(s.substring(i, i + 4).toIntOrNull(16)?.toChar() ?: bad()); i += 4
                            }
                            else -> bad()
                        }
                    }
                    c < ' ' -> bad()
                    else -> sb.append(c)
                }
            }
        }
    }
}
