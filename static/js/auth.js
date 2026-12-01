let currentTab = 'login';
let otpEmail = '';

function hideAllAlerts() {
    document.getElementById('auth-error').classList.add('hidden');
    document.getElementById('auth-info').classList.add('hidden');
}

function showAuthError(message) {
    const box = document.getElementById('auth-error');
    const msg = document.getElementById('auth-error-msg');
    document.getElementById('auth-info').classList.add('hidden');
    msg.textContent = message;
    box.classList.remove('hidden');
    lucide.createIcons({ root: box });
}

function showAuthInfo(message) {
    const box = document.getElementById('auth-info');
    const msg = document.getElementById('auth-info-msg');
    document.getElementById('auth-error').classList.add('hidden');
    msg.textContent = message;
    box.classList.remove('hidden');
    lucide.createIcons({ root: box });
}

function showOnlyView(viewId) {
    const views = [
        'auth-form',
        'forgot-email-form',
        'forgot-otp-form',
        'post-otp-choice',
        'set-password-form',
    ];
    views.forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.classList.toggle('hidden', id !== viewId);
    });

    const tabs = document.getElementById('auth-tabs');
    if (tabs) tabs.classList.toggle('hidden', viewId !== 'auth-form');
}

function switchAuthTab(tab) {
    currentTab = tab;
    const tabLogin = document.getElementById('tab-login');
    const tabRegister = document.getElementById('tab-register');
    const title = document.getElementById('auth-title');
    const subtitle = document.getElementById('auth-subtitle');
    const submitText = document.getElementById('auth-submit-text');
    const passwordHint = document.getElementById('password-hint');
    const forgotLink = document.getElementById('forgot-link');

    hideAllAlerts();
    showOnlyView('auth-form');

    if (tab === 'login') {
        tabLogin.className = 'flex-1 py-2 text-xs font-bold rounded-lg transition-all shadow-xs bg-white text-ink-900';
        tabRegister.className = 'flex-1 py-2 text-xs font-bold rounded-lg transition-all text-ink-500 hover:text-ink-900';
        title.textContent = 'The Personal Lexicon';
        subtitle.textContent = 'Sign in to access your private vocabulary vault';
        submitText.textContent = 'Enter Lexicon';
        passwordHint.classList.add('hidden');
        forgotLink.classList.remove('hidden');
    } else {
        tabRegister.className = 'flex-1 py-2 text-xs font-bold rounded-lg transition-all shadow-xs bg-white text-ink-900';
        tabLogin.className = 'flex-1 py-2 text-xs font-bold rounded-lg transition-all text-ink-500 hover:text-ink-900';
        title.textContent = 'Create Your Account';
        subtitle.textContent = 'Keep your searched words, meanings & translations private';
        submitText.textContent = 'Create Account';
        passwordHint.classList.remove('hidden');
        forgotLink.classList.add('hidden');
    }
}

async function handleAuthSubmit(e) {
    e.preventDefault();
    const email = document.getElementById('email').value.trim();
    const password = document.getElementById('password').value;
    const submitBtn = document.getElementById('auth-submit-btn');

    hideAllAlerts();
    submitBtn.disabled = true;
    submitBtn.classList.add('opacity-70');

    const endpoint = currentTab === 'login' ? '/api/auth/login' : '/api/auth/register';

    try {
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password }),
        });

        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || 'Authentication failed. Please try again.');
        }

        showToast(currentTab === 'login' ? 'Signed in successfully!' : 'Account created!', 'success');
        setTimeout(() => {
            window.location.href = '/';
        }, 450);
    } catch (err) {
        showAuthError(err.message);
    } finally {
        submitBtn.disabled = false;
        submitBtn.classList.remove('opacity-70');
    }
}

// ----------------- FORGOT PASSWORD / EMAIL OTP FLOW ----------------- #

function openForgotEmailStep() {
    hideAllAlerts();
    const existingEmail = document.getElementById('email').value.trim();
    const otpEmailInput = document.getElementById('otp-email');
    if (existingEmail && !otpEmailInput.value) {
        otpEmailInput.value = existingEmail;
    }

    document.getElementById('auth-title').textContent = 'Sign In with Email Code';
    document.getElementById('auth-subtitle').textContent = 'Enter your email to receive a 6-digit verification code';
    showOnlyView('forgot-email-form');
    lucide.createIcons();
    otpEmailInput.focus();
}

function backToSignIn() {
    switchAuthTab('login');
}

async function sendOtpRequest(email) {
    const res = await fetch('/api/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
    });
    const data = await res.json();
    if (!res.ok) {
        throw new Error(data.detail || 'Could not send verification code.');
    }
    return data;
}

async function handleRequestOtp(e) {
    e.preventDefault();
    const emailInput = document.getElementById('otp-email');
    const btn = document.getElementById('otp-send-btn');
    const btnText = document.getElementById('otp-send-text');
    otpEmail = emailInput.value.trim().toLowerCase();

    hideAllAlerts();
    btn.disabled = true;
    btn.classList.add('opacity-70');
    btnText.textContent = 'Sending Code...';

    try {
        const data = await sendOtpRequest(otpEmail);
        document.getElementById('otp-target-display').textContent = otpEmail;
        document.getElementById('otp-code').value = '';
        document.getElementById('auth-title').textContent = 'Enter 6-Digit Code';
        document.getElementById('auth-subtitle').textContent = 'Check your inbox (or spam folder) for your code';
        showOnlyView('forgot-otp-form');
        showAuthInfo(data.message);
        lucide.createIcons();
        document.getElementById('otp-code').focus();
    } catch (err) {
        showAuthError(err.message);
    } finally {
        btn.disabled = false;
        btn.classList.remove('opacity-70');
        btnText.textContent = 'Send 6-Digit Code';
    }
}

async function handleResendOtp() {
    if (!otpEmail) return openForgotEmailStep();
    const resendBtn = document.getElementById('resend-otp-btn');
    resendBtn.disabled = true;
    resendBtn.textContent = 'Sending...';
    hideAllAlerts();

    try {
        const data = await sendOtpRequest(otpEmail);
        showAuthInfo('A new 6-digit code has been sent if the account exists.');
        document.getElementById('otp-code').value = '';
        document.getElementById('otp-code').focus();
    } catch (err) {
        showAuthError(err.message);
    } finally {
        resendBtn.disabled = false;
        resendBtn.textContent = 'Resend code';
    }
}

async function handleVerifyOtp(e) {
    e.preventDefault();
    const otpInput = document.getElementById('otp-code');
    const otp = otpInput.value.replace(/\D/g, '');
    const btn = document.getElementById('otp-verify-btn');
    const btnText = document.getElementById('otp-verify-text');

    if (otp.length !== 6) {
        showAuthError('Please enter the full 6-digit code.');
        return;
    }

    hideAllAlerts();
    btn.disabled = true;
    btn.classList.add('opacity-70');
    btnText.textContent = 'Verifying...';

    try {
        const res = await fetch('/api/auth/verify-otp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: otpEmail, otp }),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || 'Invalid verification code.');
        }

        // User is now signed in! Offer optional password update or immediate entry.
        document.getElementById('verified-user-email').textContent = data.user.email;
        document.getElementById('auth-title').textContent = 'Welcome Back';
        document.getElementById('auth-subtitle').textContent = 'Your account is verified and ready';
        showOnlyView('post-otp-choice');
        showToast('Signed in with verification code!', 'success');
        lucide.createIcons();
    } catch (err) {
        showAuthError(err.message);
    } finally {
        btn.disabled = false;
        btn.classList.remove('opacity-70');
        btnText.textContent = 'Verify & Sign In';
    }
}

function showNewPasswordForm() {
    hideAllAlerts();
    document.getElementById('auth-title').textContent = 'Set a New Password';
    document.getElementById('auth-subtitle').textContent = 'Choose a new password for future sign-ins';
    showOnlyView('set-password-form');
    lucide.createIcons();
    document.getElementById('new-password').focus();
}

async function handleSetNewPassword(e) {
    e.preventDefault();
    const newPassword = document.getElementById('new-password').value;
    const confirmPassword = document.getElementById('confirm-password').value;
    const btn = document.getElementById('save-pw-btn');
    const btnText = document.getElementById('save-pw-text');

    if (newPassword !== confirmPassword) {
        showAuthError('Passwords do not match. Please re-enter.');
        return;
    }

    hideAllAlerts();
    btn.disabled = true;
    btn.classList.add('opacity-70');
    btnText.textContent = 'Updating...';

    try {
        const res = await fetch('/api/auth/set-password', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ new_password: newPassword }),
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || 'Could not update password.');
        }

        showToast('Password updated! Entering LinguaVault...', 'success');
        setTimeout(() => {
            window.location.href = '/';
        }, 450);
    } catch (err) {
        showAuthError(err.message);
        btn.disabled = false;
        btn.classList.remove('opacity-70');
        btnText.textContent = 'Update Password & Continue';
    }
}

function continueToApp() {
    window.location.href = '/';
}

// Keep OTP input strictly numeric and check URL params on load
document.addEventListener('DOMContentLoaded', () => {
    const otpInput = document.getElementById('otp-code');
    if (otpInput) {
        otpInput.addEventListener('input', (e) => {
            e.target.value = e.target.value.replace(/\D/g, '').slice(0, 6);
        });
    }

    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('tab') === 'register') {
        switchAuthTab('register');
    } else if (urlParams.get('tab') === 'forgot') {
        openForgotEmailStep();
    }
});
