@smoke
Feature: The shipped stack works as downloaded
  The compose file and the images we release, on the device's broker config and ACL.
  The simulator sends a healthy patient every 10 seconds; the tests only watch,
  except for the writes the broker must refuse.

  Background:
    Given the shipped stack is running

  Scenario: The patient reaches the bedside screen
    Then the bedside screen shows the simulated patient with a risk
    And the bedside screen confirms that there are no alarms
    And the dashboard page opens

  Scenario: The risk arrives in time
    When edge scores 3 more readings
    Then each risk arrives within 500 ms of its vitals
    And the model takes less than 100 ms each time

  Scenario: Every message follows its contract
    When vitals, risk, model status and alarm state have been sent
    Then every message follows its contract
    And every heart rate is between 30 and 200
    And the model status is ok

  Scenario: The services accept each other's messages
    When 3 readings have been sent
    Then edge and the bedside screen have rejected no vitals
    And the bedside screen never called the vitals stale

  Scenario: The broker enforces the device's access rules
    Then the broker refuses a client without an account
    And no service can write another service's topic
