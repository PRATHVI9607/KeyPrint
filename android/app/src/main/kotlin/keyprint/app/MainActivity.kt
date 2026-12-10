package keyprint.app

import android.content.Intent
import android.os.Bundle
import android.security.keystore.UserNotAuthenticatedException
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import keyprint.GateError
import keyprint.Kpf
import java.util.Base64
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {
    private lateinit var number: EditText
    private lateinit var pin: EditText
    private lateinit var status: TextView

    private val pick = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@registerForActivityResult
        val file = try {
            contentResolver.openInputStream(uri)!!.use { it.readNBytes(MAX_FILE + 1) }
        } catch (e: Exception) { return@registerForActivityResult say("cannot read file") }
        if (file.size > MAX_FILE) return@registerForActivityResult say("file too large")
        authThen { open(file) }
    }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        number = EditText(this).apply { hint = "my phone number (+...)" }
        pin = EditText(this).apply { hint = "pinned sender: signPubB64:dhPubB64" }
        status = TextView(this)
        val key = Button(this).apply { text = "Show device public key"; setOnClickListener { showKey() } }
        val open = Button(this).apply { text = "Open .kpf"; setOnClickListener { pick.launch(arrayOf("*/*")) } }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(48, 48, 48, 48)
            listOf(number, pin, key, open, status).forEach { addView(it) }
        })
        if (!DeviceKey.supported) say("needs Android 12+ (Keystore ECDH)")
    }

    private fun say(s: String) { runOnUiThread { status.text = s } }

    private fun showKey() = say("pub: " + Base64.getEncoder().encodeToString(DeviceKey.publicBytes()))

    /** Fresh strong-biometric auth; the Keystore then allows the key for DeviceKey.AUTH_WINDOW_S seconds. */
    private fun authThen(next: () -> Unit) {
        val cb = object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(r: BiometricPrompt.AuthenticationResult) = next()
            override fun onAuthenticationError(code: Int, msg: CharSequence) = say("auth failed: $msg")
        }
        BiometricPrompt(this, ContextCompat.getMainExecutor(this), cb).authenticate(
            BiometricPrompt.PromptInfo.Builder().setTitle("Unlock video")
                .setAllowedAuthenticators(BIOMETRIC_STRONG).setNegativeButtonText("Cancel").build()
        )
    }

    private fun open(file: ByteArray) = thread {
        try {
            val (s, d) = pin.text.toString().trim().split(":").map { Base64.getDecoder().decode(it) }
            val o = Kpf.open(file, number.text.toString(), s, d, System.currentTimeMillis() / 1000, DeviceKey::ecdh)
            Plain.bytes = o.stream
            runOnUiThread { startActivity(Intent(this, PlayerActivity::class.java)) }
        } catch (e: GateError) { say("refused: ${e.message}")
        } catch (e: UserNotAuthenticatedException) { say("biometric window expired")
        } catch (e: Exception) { say("error: ${e.javaClass.simpleName}") }
    }

    private companion object { const val MAX_FILE = 256 * 1024 * 1024 }
}
