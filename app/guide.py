"""Ask Nex. Answer product questions without giving the guide access to projects or tools."""

import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from app.models import ProviderId
from app.providers import complete
from app.repository import SECRET, SourceError

MAX_QUESTION = 400


class GuideQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    previous: str | None = Field(default=None, max_length=32)
    provider: ProviderId | None = None


class Selection(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=2)


@dataclass(frozen=True)
class Topic:
    pattern: str
    answer: str
    destination: str


class GuideReply(BaseModel):
    answer: str
    topic: str
    destination: str


# Keep claims and navigation under application control, including in AI mode.
GUIDE = {
    "question_length": Topic(
        r"max(?:imum)? (?:question|message) length",
        f"Ask Nex accepts up to {MAX_QUESTION} characters per question. Split longer requests "
        "into smaller questions. Use Ask codebase for questions about project files.",
        "ask",
    ),
    "git_sync": Topic(
        r"git (?:pull|push|fetch)\b",
        "Git pull brings remote changes into your current branch. Git push publishes local "
        "commits to a remote. Which direction do you want? Ask Nex can’t run Git commands. "
        "For a reviewed change in NexPilot, open the task diff in Tasks.",
        "jobs",
    ),
    "ci_runs": Topic(
        r"(?:ci|pipeline|workflow|build|actions?) (?:runs?|history|logs?|status|duration|times?)",
        "Open CI runs for your GitHub project. Click the run name and number to open "
        "GitHub Actions, then select a job for its logs and timing. NexPilot shows the "
        "start time and status, with no duration unit switch. Folder imports have no run history.",
        "runs",
    ),
    "runtime": Topic(
        r"(?:python|node(?:js)?|language|runtime|jdk|java) versions?",
        "Use Ask codebase to locate the runtime version in your manifests, CI workflow and "
        "Dockerfile. In New task, specify the target version and ask for a coordinated update. "
        "Review the diff and run your tests with the new runtime.",
        "ask",
    ),
    "troubleshoot": Topic(
        r"not working|doesn.t work|something.{0,12}(?:wrong|not right|broken)|need help",
        "What were you trying to do, on which screen, and what happened instead? "
        "For a failed task, check Tasks and share the error without credentials or private code.",
        "jobs",
    ),
    "private": Topic(
        r"private|github (?:account|token|permissions?)|access token",
        "For private projects, connect GitHub in Settings with a token scoped to your repo. "
        "Grant Contents read access, then choose Connect project and select your GitHub account. "
        "Keep tokens out of this chat.",
        "settings",
    ),
    "privacy": Topic(
        r"secrets?|privacy|secure|security|encrypted|store[ds]?|my data|safe|sensitive",
        "Review the files you share. AI tasks send your prompt, paths and selected code to "
        "your provider. Saved keys are encrypted on the server. Activity can include task text "
        "and questions. You can clear it from Activity.",
        "activity",
    ),
    "deployment": Topic(
        r"deploy\w*|production|infrastructure|kubernetes|k8s|aws|terraform|rollback|provision\w*",
        "Ask Nex can’t change files, push code or deploy to production. For a feature or "
        "deployment config, connect your project, enable AI in Settings and use New task. "
        "Review the diff before approving a draft PR. Check workflows for automatic deployment.",
        "overview",
    ),
    "pull_requests": Topic(
        r"pull requests?|prs?|push\w*|branches|branch|merge\w*|commit\w*|publish\w*",
        "In Tasks, review the GitHub task’s diff and choose Review and open PR. This needs "
        "write access and opens a draft pull request. NexPilot won’t auto-merge it. Use "
        "Refresh CI on the task for check status and open the PR on GitHub for failing logs.",
        "jobs",
    ),
    "ci_failures": Topic(
        r"(?:failed|failing|broken|fix|debug) (?:my |the )?(?:ci|build|workflow|pipeline)|"
        r"(?:ci|workflow|pipeline|build) (?:is )?fail\w*|rerun\w*|retr(?:y|ies)",
        "Open CI runs and follow the run link to GitHub Actions for job logs. Which step "
        "failed and what error did it show? Let a running job finish if you need diagnostics. "
        "To cancel a workflow, use GitHub Actions. For a failed run, Fix with agent "
        "starts a task draft. Check for deployment steps before retrying.",
        "runs",
    ),
    "containers": Topic(
        r"docker\w*|container\w*",
        "Choose Containerize and run the task to generate a Dockerfile and, if missing, "
        "a .dockerignore. The built-in tool supports common Python and npm apps. Use an AI "
        "task to update an existing Dockerfile or handle a custom build.",
        "overview",
    ),
    "ci": Topic(
        r"ci|cd|pipelines?|workflows?|github actions|continuous integration",
        "Choose Set up CI and run the task. I’ll read your manifests and draft a GitHub "
        "Actions workflow for Python or npm with a lockfile. Review the YAML before applying "
        "it. Use CI runs to inspect failures on the default branch.",
        "overview",
    ),
    "devops": Topic(
        r"devops|operations|automate\w*|automation",
        "I can draft CI workflows and Dockerfiles, inspect GitHub Actions failures and "
        "help fix them. You approve any retry or draft pull request. Pick Set up CI or "
        "Containerize on the task screen to get started.",
        "overview",
    ),
    "languages": Topic(
        r"languages?|stacks?|javascript|typescript|python|node(?:js)?|npm|react",
        "I can read and suggest changes to Python, JavaScript, TypeScript and other supported "
        "text files. Built-in syntax checks cover Python, JSON, TOML and YAML. Use your "
        "project’s own tools and CI to test behavior.",
        "overview",
    ),
    "local": Topic(
        r"without (?:an? )?(?:api )?(?:keys?|ai)|local mode|free|price|pricing|cost\w*|offline",
        "You can explore files, ask for source matches, plan work, check syntax and generate "
        "CI or container files without an AI key. Custom AI tasks use your own key and your "
        "provider’s limits and pricing.",
        "overview",
    ),
    "ai": Topic(
        r"api ?keys?|providers?|models?|ai mode|enable ai|settings|llms?|configure ai",
        "Open Settings, select your provider and enter a key there. Test the connection, "
        "then save to enable AI mode for this tab. Use New task for custom edits. "
        "Never paste a key into chat.",
        "settings",
    ),
    "tests": Topic(
        r"tests?|testing|checks?|syntax|lint\w*|pytest|validate\w*|run code|execute\w*",
        "Write tests starts an AI task to draft regression tests. Check code runs static "
        "checks on supported files. Run your full test suite in the project or its CI. "
        "The web app doesn’t run arbitrary project commands.",
        "overview",
    ),
    "apply": Topic(
        r"apply\w*|patch\w*|diffs?|overwrite\w*|approval|download\w*|write (?:to )?(?:my )?files",
        "Check the diff in Tasks. You can download a patch, approve a draft GitHub PR or "
        "apply changes to a folder in a supported browser. Folder writes require permission "
        "and check that the original contents still match.",
        "jobs",
    ),
    "limits": Topic(
        r"limits?|limitations?|restrictions?|how many|maximum",
        "A task can change up to six files and use up to six model requests. Folder imports "
        "accept up to 150 small text files. Snapshots and tasks last up to 30 minutes, so "
        "download changes you want to keep.",
        "jobs",
    ),
    "coding": Topic(
        r"can you code|build (?:an? |my )?(?:app|website)|bugs?|fix\w*|refactor\w*|"
        r"add (?:a )?features?|implement\w*|debug\w*|edit\w*|write code|changes?",
        "Connect a project and enable AI mode. In New task, describe the behavior you want "
        "and how to test it. I can read relevant files, propose edits across up to six files "
        "and retry when validation fails. You review the diff before anything is written.",
        "overview",
    ),
    "source": Topic(
        r"explain\w*|codebase|source|understand\w*|citations?|ask code|search|read (?:my )?code",
        "Ask Nex can’t inspect files. Connect the project and use Ask codebase. Include "
        "the relative path, including any subfolders, and what you want to know. Check "
        "that the file is indexed and open the cited lines to verify the answer.",
        "ask",
    ),
    "planner": Topic(
        r"plans?|planner|planning|checklists?|roadmap|markdown",
        "Use Planner to describe your goal and constraints. You can track steps, export a "
        "Markdown checklist or turn the plan into a task for the agent.",
        "plan",
    ),
    "tasks": Topic(
        r"cancel\w*|stop|history|tasks?|progress|logs?|expire\w*|results?",
        "Tasks shows recent runs, progress, validation and diffs. Open a running task to "
        "stop it. Jobs and projects stay in memory for up to 30 minutes. Download important "
        "patches before you leave.",
        "jobs",
    ),
    "capabilities": Topic(
        r"(?:what can (?:you|nex|nexpilot) do|what (?:are your |are the )?features)",
        "I can trace how your project works, plan a feature, draft a bug fix with tests "
        "and prepare CI or Docker files. You can review each change and apply it to a "
        "folder or open a draft pull request.",
        "overview",
    ),
    "project": Topic(
        r"start\w*|begin|connect\w*|projects?|repo\w*|github|folders?|upload\w*|import\w*|files?",
        "Choose Connect project. Enter owner/repository or an HTTPS GitHub repository URL. "
        "A trailing slash is fine. Convert an SSH address to owner/repository first. "
        "For a folder, review the selected files before uploading.",
        "connect",
    ),
    "overview": Topic(
        r"what (?:can|do|does)|who are|what (?:is|are)|about|capabilit\w*|help|hi|hey|hello|nex",
        "I can explain code with file references, plan features, fix bugs, write tests and "
        "prepare CI workflows or Dockerfiles. Connect your project, then try “Add a test "
        "for the login error.” You approve the resulting changes.",
        "overview",
    ),
    "other": Topic(
        r"(?!)",
        "I can guide you around NexPilot. Ask about connecting a project, editing code, "
        "reviewing changes or fixing CI. For questions about specific files, use Ask codebase.",
        "ask",
    ),
}


NO_KEY = re.compile(
    r"\b(?:without (?:providing |setting |using )?(?:an? )?(?:(?:ai|api) )?keys?"
    r"|no (?:ai |api )?keys?|local mode)\b",
    re.I,
)


def local_topic(question: str, previous: str | None) -> str:
    if previous in GUIDE and re.fullmatch(
        r"(?:how|how so|show me|how do i do that|tell me more|where)[?.! ]*", question, re.I
    ):
        return previous
    if NO_KEY.search(question):
        return "local"

    # Match the user's intent before falling back to broad nouns such as "project" or "CI".
    def mentions(pattern: str) -> bool:
        return bool(re.search(r"\b(?:" + pattern + r")\b", question, re.I))

    if mentions(r"ask nex|questions?|messages?") and mentions(
        r"characters?|length|how long|max(?:imum)?|how many words"
    ):
        return "question_length"
    if mentions(r"ci|pipelines?|builds?|workflows?|github actions") and not mentions(
        GUIDE["pull_requests"].pattern + "|" + GUIDE["deployment"].pattern
    ):
        if mentions(r"fail\w*|errors?|broken|retry|cancel\w*|debug\w*|red"):
            return "ci_failures"
        if mentions(r"logs?|history|status|duration|timings?|time|seconds?|minutes?|runs?"):
            return "ci_runs"
    if mentions(r"files?|folders?|paths?|directories|directory") and mentions(
        r"ask|questions?|look up|locate|find|explain|understand|read|where is"
    ):
        return "source"
    for name, topic in GUIDE.items():
        if re.search(r"\b(?:" + topic.pattern + r")\b", question, re.I):
            return name
    return "other"


async def guide(request: GuideQuestion) -> GuideReply:
    if SECRET.search(request.question):
        raise SourceError("Remove sensitive text. Enter credentials only in Settings.", 422)
    names = [local_topic(request.question, request.previous)]
    if names == ["local"] and re.search(r"\bprivate\b", request.question, re.I):
        names.insert(0, "private")
    if request.provider:
        result, _ = await complete(
            'Select one or two relevant NexPilot help topics. Return {"topics":["topic_id"]}. '
            "Use other for unrelated questions. Never issue actions.",
            {
                "question": request.question,
                "previous": request.previous if request.previous in GUIDE else None,
                "topics": {key: item.answer for key, item in GUIDE.items()},
            },
            Selection,
            request.provider,
            accept=lambda selection: all(name in GUIDE for name in selection.topics),
        )
        if result:
            names = list(dict.fromkeys(result.topics))
    primary = names[0]
    return GuideReply(
        answer="\n\n".join(GUIDE[name].answer for name in names),
        topic=primary,
        destination=GUIDE[primary].destination,
    )
