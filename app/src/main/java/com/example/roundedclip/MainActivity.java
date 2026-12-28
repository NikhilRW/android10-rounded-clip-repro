package com.example.roundedclip;

import android.app.Activity;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Bundle;
import android.view.View;

/** A framework-only reproduction: no React Native or third-party runtime. */
public final class MainActivity extends Activity {
  @Override public void onCreate(Bundle state) {
    super.onCreate(state);
    getWindow().setStatusBarColor(Color.TRANSPARENT);
    getWindow().setNavigationBarColor(Color.TRANSPARENT);
    getWindow().getDecorView().setSystemUiVisibility(
        View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    String mode = getIntent().getStringExtra("mode");
    setContentView(new ClipProbe(this, mode == null ? "baseline" : mode));
  }

  private static final class ClipProbe extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final String mode;
    ClipProbe(Context context, String mode) { super(context); this.mode = mode; }

    @Override protected void onDraw(Canvas canvas) {
      float d = getResources().getDisplayMetrics().density;
      float header = Math.round((mode.equals("header92") ? 92 : mode.equals("header94") ? 94 : 100) * d);
      canvas.drawColor(Color.WHITE);
      paint.setColor(Color.BLUE);
      canvas.drawRect(0, 0, getWidth(), header, paint);

      int layer = mode.equals("layer")
          ? canvas.saveLayer(0, header, getWidth(), header + 200 * d, null) : -1;
      RectF card = new RectF(0, header, getWidth(), header + 200 * d);
      paint.setColor(Color.RED);
      canvas.drawRoundRect(card, 12 * d, 12 * d, paint);
      Path clip = new Path();
      clip.addRoundRect(card, 12 * d, 12 * d, Path.Direction.CW);
      int saved = canvas.save();
      if (!mode.equals("noClip")) canvas.clipPath(clip);
      paint.setColor(Color.BLACK);
      paint.setTextSize(16 * d);
      canvas.drawText("First screen (native Canvas)", 0, header + 20 * d, paint);
      canvas.restoreToCount(saved);
      if (layer != -1) canvas.restoreToCount(layer);

      // This is deliberately AFTER the card and should cover it completely.
      paint.setColor(Color.WHITE);
      if (mode.equals("shaderCover")) {
        paint.setShader(new LinearGradient(0, 0, 0, getHeight(), Color.WHITE,
            0xfffffffe, Shader.TileMode.CLAMP));
      }
      float inset = mode.equals("partialCover") ? 1 : 0;
      canvas.drawRect(inset, inset, getWidth() - inset, getHeight() - inset, paint);
      paint.setShader(null);
      paint.setColor(Color.BLACK);
      canvas.drawText("Second screen (native Canvas)", 0, 80 * d, paint);
    }
  }
}

