"""Page object for the Web UI: selectors and player actions."""

from playwright.sync_api import Page, expect


class GamePage:
    def __init__(self, page: Page):
        self.page = page
        self.start_screen = page.locator("#start-screen")
        self.game_screen = page.locator("#game-area")
        self.game_over_screen = page.locator("#game-over-screen")
        self.summary_screen = page.locator("#summary-screen")
        self.help_screen = page.locator("#how-to-play-screen")
        self.countdown = page.locator("#countdown-text")
        self.word_items = page.locator("#current-words-list .word-item")
        self.input = page.locator("#word-input")
        self.score = page.locator("#total-score")
        self.round_score = page.locator("#round-score")
        self.lives = page.locator("#lives-count")
        self.timer = page.locator("#time-remaining")
        self.shuffle_button = page.locator("#shuffle-btn")
        self.warning_toast = page.locator(".toast.warning")
        self.miss_icon = page.locator(".miss-icon")

    def advance(self, seconds: float) -> None:
        """Move the browser clock forward, firing the timers that fall due."""
        self.page.clock.run_for(int(seconds * 1000))

    def choose_language(self, lang: str) -> None:
        self.page.locator(f'.lang-btn[data-lang="{lang}"]').click()

    def finish_countdown(self) -> None:
        self.advance(3)
        expect(self.game_screen).to_be_visible()

    def start(self, lang: str = "en") -> None:
        self.choose_language(lang)
        self.page.locator("#start-btn").click()
        self.finish_countdown()

    def words(self) -> set[str]:
        expect(self.word_items).to_have_count(5)
        return set(self.word_items.all_text_contents())

    def guess(self, word: str) -> None:
        """Submit a Guess that the server will see, and wait for its answer."""
        self.input.fill(word)
        with self.page.expect_response(lambda response: response.url.endswith("/play")):
            self.input.press("Enter")
        # Wait until submitWord() has finished reading the response and updating the DOM/timers.
        expect(self.input).to_have_value("")

    def open_help(self) -> None:
        with self.page.expect_response(lambda response: response.url.endswith("/pause")):
            self.page.locator("#info-btn").click()
        expect(self.help_screen).to_be_visible()

    def close_help(self) -> None:
        with self.page.expect_response(lambda response: response.url.endswith("/resume")):
            self.page.locator("#close-instructions-btn").click()
        expect(self.game_screen).to_be_visible()

    def quit(self) -> None:
        self.page.locator("#quit-btn").click()
        expect(self.summary_screen).to_be_visible()
