<script setup lang="ts">
import { ConfirmModal, PasswordInput } from "@citadel/ui";
import { computed, nextTick, reactive, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import AuthCard from "../../../components/auth/AuthCard.vue";
import { errorMessage } from "../../../utils/errors";
import { safeRedirect } from "../../../router/redirect";
import { useAuthStore } from "../../../stores/auth";
import { isDesktop, serverBase } from "../../../utils/server";

// One page for /login and /register. The route only changes `mode`; the card and fields stay mounted,
// so switching morphs them in place. Registration has two layers: invite + email, then username + password.
const props = defineProps<{ mode: "login" | "register" }>();

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const desktop = isDesktop();
const register = computed(() => props.mode === "register");
const step = ref<"invite" | "account">("invite");
const form = reactive({ username: "", email: "", password: "", repeat: "", invite_code: "" });
const showPassword = ref(false);
const error = ref("");
const busy = ref(false);
const username = ref<HTMLInputElement>();
const invite = ref<HTMLInputElement>();

const inviteLayer = computed(() => register.value && step.value === "invite");
const accountLayer = computed(() => !register.value || step.value === "account");
// Hidden text must be typed twice; shown text needs no repeat.
const repeatLayer = computed(() => register.value && step.value === "account" && !showPassword.value);
const title = computed(() => (register.value ? "Create an account" : "Log in"));
const subtitle = computed(() =>
  !register.value ? "Welcome back to Ember."
    : step.value === "invite" ? "Registration needs an invite code sent to your email."
      : "Choose your username and password.");
const action = computed(() => (!register.value ? "Log in" : step.value === "invite" ? "Next" : "Create account"));
const STEPS = computed(() => [register.value ? "Creating your account" : "Logging you in", "Preparing your workspace", "Loading your chats"]);

watch(() => props.mode, (mode) => {
  step.value = "invite";
  error.value = "";
  form.repeat = "";
  void nextTick(() => (mode === "register" ? invite : username).value?.focus());
});

// Leaving the second layer loses the typed username and password: ask first.
const leaveOpen = ref(false);
function guardLogin(event: MouseEvent): void {
  if (!(register.value && step.value === "account")) return;
  event.preventDefault();
  leaveOpen.value = true;
}
function leave(): void {
  leaveOpen.value = false;
  void router.push({ name: "login" });
}

function back(reason = ""): void {
  error.value = reason;
  step.value = "invite";
  void nextTick(() => invite.value?.focus());
}

// Step one only gathers the invite and email. Nothing is checked here: the server judges both when the account is created.
async function next(): Promise<void> {
  step.value = "account";
  await nextTick();
  username.value?.focus();
}

async function finish(): Promise<void> {
  if (repeatLayer.value && form.repeat !== form.password) {
    error.value = "The two passwords do not match.";
    return;
  }
  busy.value = true;
  try {
    if (register.value) {
      await auth.register({
        username: form.username.trim(),
        email: form.email.trim(),
        password: form.password,
        invite_code: form.invite_code.trim(),
      });
      form.invite_code = "";
      form.password = form.repeat = "";
      await router.replace({ name: "chat" });
    } else {
      await auth.login(form.username.trim(), form.password);
      form.password = "";
      await router.replace(safeRedirect(route.query.redirect));
    }
  } finally {
    busy.value = false;
  }
}

async function submit(): Promise<void> {
  if (busy.value) return;
  error.value = "";
  if (inviteLayer.value) return void next();
  try {
    await finish();
  } catch (err) {
    error.value = errorMessage(err);
    // A bad invite or a mismatched email belongs to layer one: take the user back there with the reason.
    if (register.value && /invite/i.test(error.value)) back(error.value);
  }
}
</script>

<template>
  <AuthCard :title="title" :subtitle="subtitle" :working="busy" :steps="STEPS">
    <form @submit.prevent="submit">
      <p v-if="desktop && !register" class="server">Server: {{ serverBase() }} <RouterLink to="/connect">Change</RouterLink></p>

      <ol v-if="register" class="steps" aria-label="Registration steps">
        <li :class="{ on: true, done: step === 'account' }" :aria-current="step === 'invite' ? 'step' : undefined">
          <!-- A finished step is a button that goes back to it; the current one is plain. -->
          <button type="button" class="step" :disabled="step === 'invite' || busy" @click="back()"><i></i>Invite</button>
        </li>
        <li :class="{ on: step === 'account' }" :aria-current="step === 'account' ? 'step' : undefined"><span class="step"><i></i>Account</span></li>
      </ol>

      <div class="reveal" :class="{ open: inviteLayer }" :inert="!inviteLayer">
        <div class="reveal-inner">
          <label>
            Invite code
            <input ref="invite" v-model="form.invite_code" placeholder="10-character code from your invite" autocomplete="off" spellcheck="false" :required="inviteLayer" />
          </label>
          <div class="field">
            <label>
              Email
              <input v-model="form.email" type="email" placeholder="name@example.com" autocomplete="email" aria-describedby="invite-email-hint" :required="inviteLayer" />
            </label>
            <p id="invite-email-hint" class="notice hint">Use the email address the invite was sent to.</p>
          </div>
        </div>
      </div>

      <div class="reveal" :class="{ open: accountLayer }" :inert="!accountLayer">
        <div class="reveal-inner">
          <label>
            Username
            <input
              ref="username"
              v-model="form.username"
              :placeholder="register ? '3-80 letters, digits, . - _' : 'Your username'"
              autocomplete="username"
              :minlength="register ? 3 : undefined"
              :maxlength="register ? 80 : undefined"
              :pattern="register ? '[A-Za-z0-9_.\\-]+' : undefined"
              :title="register ? 'Letters, digits, dot, dash and underscore' : undefined"
              :required="accountLayer"
            />
          </label>
          <PasswordInput
            label="Password"
            v-model="form.password"
            v-model:visible="showPassword"
            :placeholder="register ? 'At least 8 characters' : 'Your password'"
            :autocomplete="register ? 'new-password' : 'current-password'"
            :minlength="register ? 8 : undefined"
            :required="accountLayer"
          />
        </div>
      </div>

      <div class="reveal" :class="{ open: repeatLayer }" :inert="!repeatLayer">
        <div class="reveal-inner">
          <label>
            Repeat password
            <input v-model="form.repeat" type="password" placeholder="Type the password again" autocomplete="new-password" :required="repeatLayer" />
          </label>
        </div>
      </div>

      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="primary" :disabled="busy" :aria-busy="busy">
        <Transition name="swap" mode="out-in"><span :key="action">{{ action }}</span></Transition>
      </button>
    </form>
    <template #footer>
      <Transition name="swap" mode="out-in">
        <span v-if="register" key="register">Already registered? <RouterLink to="/login" @click.capture="guardLogin">Log in</RouterLink></span>
        <span v-else key="login">Have an invite code? <RouterLink to="/register">Create an account</RouterLink></span>
      </Transition>
    </template>
    <ConfirmModal
      v-if="leaveOpen"
      :open="leaveOpen"
      title="Leave registration?"
      message="Your invite is checked, but the username and password you entered will be lost."
      confirm-label="Leave"
      danger
      @confirm="leave"
      @close="leaveOpen = false"
    />
  </AuthCard>
</template>

<style scoped>
.steps { display: flex; gap: 8px; margin: 0; padding: 0; list-style: none; }
.steps li { flex: 1; min-width: 0; font-weight: 600; color: var(--muted); transition: color 0.3s ease; }
.step { display: flex; flex-direction: column; gap: 4px; width: 100%; padding: 0; border: none; border-radius: var(--radius-sm); font: inherit; color: inherit; text-align: left; background: none; }
button.step:not(:disabled) { cursor: pointer; }
button.step:not(:disabled):hover { color: var(--accent); }
.steps li.on { color: var(--text); }
.steps i { display: block; height: 4px; border-radius: var(--radius-full); background: var(--border); transition: background 0.35s ease; }
.steps li.on i { background: var(--accent); }
.server {
  margin: -8px 0 0;
  color: var(--muted);
  overflow-wrap: anywhere;
}
/* Each layer: the grid row eases 0fr -> 1fr, so the card grows with it and the fields keep their values. */
.reveal {
  display: grid;
  grid-template-rows: 0fr;
  margin-bottom: calc(-1 * var(--gap));
  opacity: 0;
  transition: grid-template-rows 0.35s cubic-bezier(0.2, 0.8, 0.2, 1), opacity 0.25s ease, margin 0.35s cubic-bezier(0.2, 0.8, 0.2, 1);
}
.reveal.open { grid-template-rows: 1fr; margin-bottom: 0; opacity: 1; }
.reveal-inner { display: flex; flex-direction: column; gap: var(--gap); min-height: 0; overflow: hidden; margin: -4px; padding: 4px; }
.field { display: flex; flex-direction: column; gap: 4px; }
.hint { margin: 0; font-size: 12px; font-style: italic; }
.swap-enter-active, .swap-leave-active { transition: opacity 0.12s ease; }
.swap-enter-from, .swap-leave-to { opacity: 0; }
</style>
