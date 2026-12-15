
let chatGroup = "default";
let selectedAnswer = "";
let currentQuestion = null;
let selectedImage = null;
let student = null;

const $ = id => document.getElementById(id);

async function api(url, data = null, method = "POST") {
    const options = {
        method,
        headers: {}
    };

    if (data !== null) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(data);
    }

    const response = await fetch(url, options);
    const result = await response.json();

    if (!response.ok) {
        throw new Error(result.error || "Something went wrong.");
    }

    return result;
}

function notify(message) {
    const box = $("notification");

    if (!box) return;

    box.textContent = message;
    box.classList.add("show");

    setTimeout(() => box.classList.remove("show"), 3000);
}

function showLogin() {
    $("registerForm").classList.add("hidden");
    $("loginForm").classList.remove("hidden");
    $("authMessage").textContent = "";
}

function showRegister() {
    $("loginForm").classList.add("hidden");
    $("registerForm").classList.remove("hidden");
    $("authMessage").textContent = "";
}

async function register() {
    try {
        const result = await api("/api/register", {
            name: $("registerName").value.trim(),
            email: $("registerEmail").value.trim(),
            password: $("registerPassword").value,
            confirm_password: $("registerConfirm").value
        });

        student = result.name;

        $("categoryPage").classList.remove("hidden");
        $("authPage").classList.add("hidden");

    } catch (error) {
        $("authMessage").textContent = error.message;
    }
}

async function login() {
    try {
        const result = await api("/api/login", {
            email: $("loginEmail").value.trim(),
            password: $("loginPassword").value
        });

        student = result.name;
        await startApp();

    } catch (error) {
        $("authMessage").textContent = error.message;
    }
}

async function logout() {
    try {
        await api("/api/logout", {});
        window.location.reload();

    } catch (error) {
        notify(error.message);
    }
}

async function saveCategory() {
    try {
        await api("/api/category", {
            category: $("categorySelect").value
        });

        notify("Your learning category has been saved.");
        await startApp();

    } catch (error) {
        notify(error.message);
    }
}

async function updateCategory() {
    try {
        const result = await api("/api/category", {
            category: $("newCategory").value
        });

        $("currentCategory").textContent = result.category;

        notify("Learning category updated.");

        await loadDashboard();
        showSection("mainSection");

    } catch (error) {
        notify(error.message);
    }
}

async function startApp() {
    $("authPage").classList.add("hidden");
    $("categoryPage").classList.add("hidden");
    $("appPage").classList.remove("hidden");

    const result = await api("/api/me", null, "GET");

    if (!result.logged_in) {
        $("appPage").classList.add("hidden");
        $("authPage").classList.remove("hidden");
        return;
    }

    student = result.name;

    $("studentName").textContent = student;
    $("currentCategory").textContent = result.category;
    $("newCategory").value = result.category;

    await loadHistory();
    await loadDashboard();

    updateQuota(result.responses);
}

function toggleMenu() {
    $("navigation").classList.toggle("hidden");
}

function showSection(id) {
    document.querySelectorAll(".content-section").forEach(section => {
        section.classList.add("hidden");
    });

    $(id).classList.remove("hidden");
    $("navigation").classList.add("hidden");

    if (id === "dashboardSection") {
        loadDashboard();
    }
}

function addMessage(message, type) {
    const bubble = document.createElement("div");

    bubble.className = "chat-bubble " + type;
    bubble.textContent = message;

    $("chatMessages").appendChild(bubble);
    $("chatMessages").scrollTop = $("chatMessages").scrollHeight;

    return bubble;
}

async function loadHistory() {
    try {
        const result = await api(
            "/api/history?chat_group=" + encodeURIComponent(chatGroup),
            null,
            "GET"
        );

        $("chatMessages").innerHTML = "";

        result.chats.forEach(chat => {
            addMessage(chat.message, "user");
            addMessage(chat.reply, "ai");
        });

    } catch (error) {
        notify(error.message);
    }
}

async function sendMessage() {
    const message = $("chatInput").value.trim();

    if (!message && !selectedImage) {
        notify("Write a message or choose an image.");
        return;
    }

    const button = $("sendButton");

    button.disabled = true;
    button.textContent = "...";

    if (message) {
        addMessage(message, "user");
    }

    const image = selectedImage;

    if (image) {
        addMessage("Image attached", "user");
    }

    $("chatInput").value = "";
    selectedImage = null;
    $("imageInput").value = "";

    try {
        const result = await api("/api/chat", {
            message,
            image,
            chat_group: chatGroup
        });

        addMessage(result.reply, "ai");

        updateQuota(result.responses);

        if ($("replyMode").value === "voice") {
            speak(result.reply);
        }

    } catch (error) {
        addMessage(error.message, "ai");

        if (error.message.toLowerCase().includes("quota")) {
            showSection("premiumSection");
        }

    } finally {
        button.disabled = false;
        button.textContent = "Send";
    }
}

$("chatInput").addEventListener("keydown", event => {
    if (event.key === "Enter") {
        sendMessage();
    }
});

$("imageInput").addEventListener("change", event => {
    const file = event.target.files[0];

    if (!file) return;

    if (!file.type.startsWith("image/")) {
        notify("Choose an image file.");
        return;
    }

    if (file.size > 4 * 1024 * 1024) {
        notify("Image must be smaller than 4 MB.");
        return;
    }

    const reader = new FileReader();

    reader.onload = () => {
        selectedImage = reader.result;
        notify("Image attached. Send your question.");
    };

    reader.readAsDataURL(file);
});

function newChat() {
    chatGroup = "chat-" + Date.now();

    $("chatMessages").innerHTML = "";

    $("navigation").classList.add("hidden");

    showSection("mainSection");

    notify("A new chat has started.");
}

async function generateManual() {
    const topic = $("manualTopic").value.trim();

    if (!topic) {
        notify("Enter a topic first.");
        return;
    }

    $("manualOutput").textContent = "Creating your study manual...";

    try {
        const result = await api("/api/manual", { topic });

        $("manualOutput").textContent = result.manual;

        updateQuota(result.responses);

    } catch (error) {
        $("manualOutput").textContent = error.message;

        if (error.message.toLowerCase().includes("quota")) {
            showSection("premiumSection");
        }
    }
}

async function generateQuestion() {
    const topic = $("questionTopic").value.trim() || "general revision";

    $("questionCard").classList.remove("hidden");
    $("questionText").textContent = "Generating question...";
    $("questionOptions").innerHTML = "";
    $("questionFeedback").textContent = "";
    $("nextQuestion").classList.add("hidden");

    try {
        const result = await api("/api/question", { topic });

        currentQuestion = result.question;
        selectedAnswer = "";

        $("questionText").textContent = currentQuestion.question;

        currentQuestion.options.forEach((option, index) => {
            const letter = ["A", "B", "C", "D"][index];
            const button = document.createElement("button");

            button.textContent = letter + ". " + option;

            button.onclick = () => {
                selectedAnswer = letter;

                document.querySelectorAll("#questionOptions button")
                    .forEach(item => item.classList.remove("selected"));

                button.classList.add("selected");
            };

            $("questionOptions").appendChild(button);
        });

        updateQuota(result.responses);

    } catch (error) {
        $("questionText").textContent = error.message;

        if (error.message.toLowerCase().includes("quota")) {
            showSection("premiumSection");
        }
    }
}

async function submitAnswer() {
    if (!currentQuestion || !selectedAnswer) {
        notify("Choose an answer first.");
        return;
    }

    try {
        const result = await api("/api/answer", {
            answer: selectedAnswer,
            correct_answer: currentQuestion.correct_answer
        });

        $("questionFeedback").textContent =
            (result.correct
                ? "Correct! +10 points. "
                : "Not quite. -10 points. ") +
            currentQuestion.explanation;

        $("nextQuestion").classList.remove("hidden");

        await loadDashboard();

    } catch (error) {
        notify(error.message);
    }
}

async function loadDashboard() {
    try {
        const result = await api("/api/dashboard", null, "GET");

        $("dashName").textContent = result.name;
        $("dashPoints").textContent = result.points;
        $("dashCategory").textContent = result.category;
        $("dashAnswered").textContent = result.answered;

    } catch (error) {
        notify(error.message);
    }
}

function updateQuota(count) {
    $("quotaText").textContent =
        Math.max(0, 15 - count) + " free AI responses remaining";
}

function speak(text) {
    if (!("speechSynthesis" in window)) {
        notify("Voice is not supported by this browser.");
        return;
    }

    window.speechSynthesis.cancel();

    const speech = new SpeechSynthesisUtterance(text);

    speech.lang = "en-US";
    speech.rate = 0.95;
    speech.pitch = 1;
    speech.volume = 1;

    window.speechSynthesis.speak(speech);
}

function saveSettings() {
    document.body.classList.toggle(
        "light",
        $("appearance").value === "light"
    );

    localStorage.setItem(
        "kawiAppearance",
        $("appearance").value
    );

    localStorage.setItem(
        "kawiReplyMode",
        $("replyMode").value
    );

    notify("Settings saved.");
}

function loadSettings() {
    const appearance =
        localStorage.getItem("kawiAppearance") || "dark";

    const replyMode =
        localStorage.getItem("kawiReplyMode") || "text";

    $("appearance").value = appearance;
    $("replyMode").value = replyMode;

    document.body.classList.toggle("light", appearance === "light");
}

function premiumNotice() {
    notify("This section has not yet been configured.");
}

window.addEventListener("DOMContentLoaded", async () => {
    const logo = $("splashLogo");
    const letters = "KAWI";

    for (const letter of letters) {
        logo.textContent += letter;

        await new Promise(resolve => setTimeout(resolve, 180));
    }

    await new Promise(resolve => setTimeout(resolve, 2200));

    $("splash").classList.add("hidden");

    loadSettings();

    try {
        const result = await api("/api/me", null, "GET");

        if (result.logged_in) {
            await startApp();
        } else {
            $("authPage").classList.remove("hidden");
        }

    } catch (error) {
        $("authPage").classList.remove("hidden");
        notify(error.message);
    }
});
