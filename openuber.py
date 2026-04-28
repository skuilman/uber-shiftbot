import time
import uiautomator2 as u2

PACKAGE_NAME = "com.ubercab.driver"

MENU_ID = "com.ubercab.driver:id/glide_bottom_nav_menu"
PLANNER_TEXT = "Planner"

START_BUTTON_ID = "com.ubercab.driver:id/profile_entry"
START_BUTTON_DESC = "Startknop"
GO_TEXT = "GAAN"
OFFLINE_TEXT = "Je bent offline"

AGENDA_BUTTON_ID = "com.ubercab.driver:id/status_assistant_agenda_button"
AGENDA_DESC = "Agenda"
DIRECT_PLANNER_CTA_ID = "com.ubercab.driver:id/action_section_view_cta"


class UberNavigator:
    def __init__(self):
        self.d = u2.connect()

    def wait(self, seconds=1):
        time.sleep(seconds)

    def exists(self, timeout=3, **selector):
        try:
            return self.d(**selector).wait(timeout=timeout)
        except Exception:
            return False

    def click(self, **selector):
        self.d(**selector).click()

    def click_if_exists(self, timeout=2, **selector):
        if self.exists(timeout=timeout, **selector):
            self.click(**selector)
            return True
        return False

    def is_app_open(self):
        try:
            current = self.d.app_current()
            return current.get("package") == PACKAGE_NAME
        except Exception:
            return False

    def is_planner_open(self):
        return (
            self.exists(text="Planner", timeout=1)
            and self.exists(text="Alle zones", timeout=1)
        )

    def is_home_screen_open(self):
        return (
            self.exists(resourceId=START_BUTTON_ID, description=START_BUTTON_DESC, timeout=1)
            or self.exists(text=GO_TEXT, timeout=1)
            or self.exists(text=OFFLINE_TEXT, timeout=1)
            or self.exists(resourceId=AGENDA_BUTTON_ID, timeout=1)
            or self.exists(resourceId=DIRECT_PLANNER_CTA_ID, text=PLANNER_TEXT, timeout=1)
        )

    def open_app(self):
        print("Opening Uber app...")
        self.d.app_start(PACKAGE_NAME)
        self.wait(3)

    def click_direct_planner_if_present(self):
        print("Checking for direct Planner entry...")

        if self.exists(resourceId=DIRECT_PLANNER_CTA_ID, text=PLANNER_TEXT, timeout=2):
            print("Direct Planner entry found")
            self.click(resourceId=DIRECT_PLANNER_CTA_ID, text=PLANNER_TEXT)
            self.wait(2)
            return True

        return False

    def click_agenda_if_present(self):
        print("Checking for Agenda button...")

        if self.exists(resourceId=AGENDA_BUTTON_ID, timeout=2):
            print("Agenda button found via resourceId")
            self.click(resourceId=AGENDA_BUTTON_ID)
            self.wait(2)
            return True

        if self.exists(description=AGENDA_DESC, timeout=2):
            print("Agenda button found via description")
            self.click(description=AGENDA_DESC)
            self.wait(2)
            return True

        return False

    def click_home_button_if_present(self):
        print("Checking for home/start button...")

        if self.exists(resourceId=START_BUTTON_ID, description=START_BUTTON_DESC, timeout=2):
            print("Home/start button found via resourceId + description")
            self.click(resourceId=START_BUTTON_ID, description=START_BUTTON_DESC)
            self.wait(2)
            return True

        if self.exists(text=GO_TEXT, timeout=2):
            print("GAAN button found")
            self.click(text=GO_TEXT)
            self.wait(2)
            return True

        return False

    def open_menu(self):
        print("Opening menu...")

        if self.exists(resourceId=MENU_ID, timeout=5):
            self.click(resourceId=MENU_ID)
            return

        if self.exists(description="Menu", timeout=3):
            self.click(description="Menu")
            return

        if self.exists(text="Menu", timeout=3):
            self.click(text="Menu")
            return

        raise RuntimeError("Menu button not found")

    def open_planner(self):
        print("Opening planner...")

        if self.exists(text=PLANNER_TEXT, timeout=5):
            self.click(text=PLANNER_TEXT)
            return

        raise RuntimeError("Planner button not found")

    def ensure_planner_open(self):
        if not self.is_app_open():
            self.open_app()
        else:
            print("App already open")

        if self.is_planner_open():
            print("Planner already open")
            return True

        if self.is_home_screen_open():
            print("Home/start screen detected")

            if self.click_direct_planner_if_present():
                if self.is_planner_open():
                    print("Planner opened via direct Planner entry")
                    return True

            if self.click_agenda_if_present():
                if self.is_planner_open():
                    print("Planner opened via Agenda")
                    return True

            clicked = self.click_home_button_if_present()
            if clicked:
                if self.is_planner_open():
                    print("Planner already open after home click")
                    return True
            else:
                print("No direct route clicked from home/start screen")

        self.open_menu()
        self.wait(1.5)

        self.open_planner()
        self.wait(2)

        if self.is_planner_open():
            print("Planner successfully opened")
            return True
        else:
            raise RuntimeError("Failed to open Planner ❌")


def main():
    bot = UberNavigator()

    try:
        bot.ensure_planner_open()
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    main()