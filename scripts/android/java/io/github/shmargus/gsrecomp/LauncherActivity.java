package io.github.shmargus.gsrecomp;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

// What the app's icon and the build's notification open. It shows nothing:
// with the app already open it gives way to what is on top of it, the game
// or the session, and otherwise it starts the collection window. That window
// used to be the icon's activity and "singleTask", for which Android closes
// everything above it, so Home and the icon ended a running game. The name
// stays from then: icons on home screens keep it.
// Not a GsrActivity: a second SDL activity would disturb the open one.
public class LauncherActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (isTaskRoot()) startActivity(new Intent(this, CollectionActivity.class));
        finish();
    }
}
