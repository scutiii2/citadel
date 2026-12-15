<script setup lang="ts">
import { AuthCard, PasswordInput } from "@citadel/ui";
import { nextTick, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { authClient } from "../api/AuthClient";
import { ApiError } from "../api/http";
import { safeRedirect } from "../router/redirect";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const usernamePattern = String.raw`[A-Za-z0-9_.\-]+`;
const setup = ref<boolean | null>(null);
const loading = ref(true);
const username = ref("");
const email = ref("");
const code = ref("");
const password = ref("");
const repeat = ref("");
const visible = ref(false);
const error = ref("");
const codeInvalid = ref(false);
const mismatch = ref(false);
const busy = ref(false);
const notice = ref("");
const codeField = ref<HTMLInputElement>();
const usernameField = ref<HTMLInputElement>();

async function checkSetup() {
  loading.value = true;
  error.value = "";
  try {
    setup.value = (await authClient.setupStatus()).required;
    if (setup.value && !username.value) username.value = "admin";
  } catch {
    error.value = "Could not check whether Portcullis is ready. Check the server and try again.";
  } finally {
    loading.value = false;
  }
  await nextTick();
  (setup.value ? codeField.value : usernameField.value)?.focus();
}
onMounted(checkSetup);

async function submit(): Promise<void> {
  if (busy.value || setup.value === null) return;
  error.value = "";
  codeInvalid.value = false;
  mismatch.value = setup.value && !visible.value && password.value !== repeat.value;
  if (mismatch.value) return;
  busy.value = true;
  try {
    if (setup.value) {
      await authClient.setup(username.value.trim(), email.value.trim(), password.value, code.value.trim());
      setup.value = false;
      code.value = email.value = password.value = repeat.value = "";
      visible.value = false;
      notice.value = "Administrator created. Log in with your new password.";
      await nextTick();
      usernameField.value?.focus();
    } else {
      await auth.login(username.value.trim(), password.value);
      password.value = "";
      await router.replace(safeRedirect(route.query.redirect));
    }
  } catch (err) {
    if (setup.value && err instanceof ApiError && err.status === 409) {
      await checkSetup();
      if ((setup.value as boolean | null) === false) {
        code.value = email.value = password.value = repeat.value = "";
        visible.value = false;
        notice.value = "Setup is already complete. Log in to continue.";
      } else if (!error.value) {
        error.value = err.message;
      }
    } else {
      codeInvalid.value = setup.value === true && err instanceof ApiError && err.status === 403;
      error.value = err instanceof Error ? err.message : String(err);
    }
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <AuthCard :title="setup ? 'Set up Portcullis' : 'Log in'" :subtitle="setup ? 'Create the first administrator.' : 'Welcome back to Ember.'">
    <p v-if="loading" role="status" class="notice">Checking Portcullis…</p>
    <template v-else-if="setup === null">
      <p role="alert" class="error">{{ error }}</p>
      <button type="button" class="primary" @click="checkSetup">Try again</button>
    </template>
    <form v-else @submit.prevent="submit">
      <p v-if="notice" role="status" class="notice">{{ notice }}</p>
      <label v-if="setup">
        Setup code
        <input ref="codeField" v-model="code" type="password" autocomplete="off" placeholder="Code from the Portcullis logs"
               required maxlength="128" aria-describedby="setup-help" :aria-invalid="codeInvalid" :aria-errormessage="codeInvalid ? 'setup-error' : undefined" />
        <small id="setup-help">Run <code>docker compose logs portcullis</code> and copy the latest first-run code.</small>
        <span v-if="codeInvalid" id="setup-error" role="alert" class="error">{{ error }}</span>
      </label>
      <label>
        Username
        <input ref="usernameField" v-model="username" autocomplete="username"
               placeholder="admin" required :minlength="setup ? 3 : undefined" maxlength="80" :pattern="setup ? usernamePattern : undefined" />
      </label>
      <label v-if="setup">
        Email
        <input v-model="email" type="email" autocomplete="email" placeholder="name@example.com" required maxlength="255" />
      </label>
      <PasswordInput label="Password" v-model="password" v-model:visible="visible"
                     :autocomplete="setup ? 'new-password' : 'current-password'" :minlength="setup ? 8 : undefined"
                     :placeholder="setup ? 'At least 8 characters' : 'Your password'" maxlength="1024" required />
      <template v-if="setup && !visible">
        <PasswordInput label="Repeat password" v-model="repeat" autocomplete="new-password" placeholder="Repeat your password"
                       required maxlength="1024" :aria-invalid="mismatch" :aria-describedby="mismatch ? 'setup-repeat-error' : undefined" />
        <p v-if="mismatch" id="setup-repeat-error" role="alert" class="error">Passwords do not match.</p>
      </template>
      <p v-if="error && !codeInvalid" role="alert" class="error">{{ error }}</p>
      <button class="primary" :disabled="busy" :aria-busy="busy">{{ setup ? 'Create administrator' : 'Log in' }}</button>
    </form>
  </AuthCard>
</template>
