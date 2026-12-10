package keyprint.app

import android.net.Uri
import android.os.Bundle
import android.view.WindowManager
import androidx.appcompat.app.AppCompatActivity
import androidx.media3.common.MediaItem
import androidx.media3.datasource.ByteArrayDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.ui.PlayerView

class PlayerActivity : AppCompatActivity() {
    private var player: ExoPlayer? = null

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        // No screenshots, screen recording, or recents thumbnail of the decrypted video.
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        val data = Plain.bytes ?: return finish()
        val view = PlayerView(this)
        setContentView(view)
        // ByteArrayDataSource keeps everything in RAM: nothing is written to disk.
        val src = ProgressiveMediaSource.Factory(DataSource.Factory { ByteArrayDataSource(data) })
            .createMediaSource(MediaItem.fromUri(Uri.EMPTY))
        player = ExoPlayer.Builder(this).build().also { view.player = it; it.setMediaSource(src); it.prepare(); it.play() }
    }

    override fun onDestroy() {
        player?.release()
        Plain.clear()
        super.onDestroy()
    }
}
