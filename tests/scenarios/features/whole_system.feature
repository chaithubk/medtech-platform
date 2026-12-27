Feature: From the patient monitor to the nurse and the alarm history
  Publisher, edge, bedside screen and cloud run together, as they do on a device.

  Background:
    Given the whole system is running

  Scenario Outline: A simulated patient's risk reaches the bedside screen and the cloud
    When the simulator sends a <condition> patient
    Then the bedside screen shows <level> risk and <alarm>
    And the cloud stores the same patient with <level> risk

    Examples:
      | condition | level | alarm                      |
      | healthy   | LOW   | no alarm                   |
      | critical  | HIGH  | the alarm Sepsis risk high |

  Scenario: A new patient is never shown with the previous patient's risk
    Given the bedside screen shows a patient's risk
    When the next patient's vitals arrive before edge has scored them
    Then the bedside screen shows the new patient without a risk

  Scenario: One bad sample raises no alarm
    Given a healthy patient
    When one bad sample arrives between normal ones
    Then no alarm was raised

  Scenario: Slow sepsis raises the risk alarm within 3 minutes
    Given a patient who was healthy for 10 minutes
    When the patient develops sepsis
    Then the sepsis risk alarm is raised within 18 samples, 10 seconds apart

  Scenario: A stopped heart raises HIGH alarms
    Given a healthy patient
    When the patient's heart and breathing stop
    Then the bedside screen shows HIGH alarms for heart, breathing, oxygen and blood pressure
    And the bedside screen shows a heart rate of 0 and no sepsis risk
    And the cloud history has the same alarms
    When the heart beats again
    Then the bedside screen shows the sepsis risk again

  Scenario: A broken sensor is not mistaken for a stopped heart
    Given a healthy patient
    When the sensor sends impossible heart rates
    Then the bedside screen shows a technical alarm and no patient alarm

  Scenario: An acknowledged alarm alerts again when the patient gets worse
    Given a patient with a low oxygen alarm
    And a nurse has acknowledged the alarm
    When the oxygen level stays the same
    Then the alarm stays acknowledged
    When the oxygen level falls to 31%
    Then the same alarm is unacknowledged again
    And the cloud history shows that it was raised again

  Scenario: An alarm survives an edge crash
    Given a patient with a low oxygen alarm
    When edge crashes and starts again
    Then the bedside screen still shows the same alarm

  Scenario: Only a signed-in nurse can end an alarm
    Given a patient with a low oxygen alarm
    And the oxygen level is normal again
    When someone acknowledges the alarm without signing in
    Then the request is refused and the alarm stays on screen
    When a nurse signs in and acknowledges the alarm
    Then the alarm leaves the screen
    And the cloud history shows who acknowledged it

  Scenario: Silence from edge is never shown as "no alarms"
    Given the bedside screen confirms that alarms are monitored
    When edge stops responding
    Then the bedside screen says alarm monitoring is unavailable

  Scenario: A database outage loses no alarm
    Given the cloud database is down
    When a patient's vitals become critical
    Then the bedside screen shows the alarms
    And the cloud history has every alarm event once the database is back
