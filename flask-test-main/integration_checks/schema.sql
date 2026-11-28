-- Disposable test fixture derived from the application's executed SQL.
-- This is not an export or validation of the production database/model.
DROP TABLE IF EXISTS Standard_Rules;
DROP TABLE IF EXISTS Remediations;
DROP TABLE IF EXISTS Save;
DROP TABLE IF EXISTS Rules;
DROP TABLE IF EXISTS Standards;

CREATE TABLE Standards (
  Standard_ID INT PRIMARY KEY,
  Name VARCHAR(255) NOT NULL UNIQUE
);
CREATE TABLE Rules (
  Rule_ID INT PRIMARY KEY,
  Description TEXT NOT NULL,
  Importance TEXT NOT NULL
);
CREATE TABLE Standard_Rules (
  Standard_ID INT NOT NULL,
  Rule_ID INT NOT NULL,
  PRIMARY KEY (Standard_ID, Rule_ID),
  FOREIGN KEY (Standard_ID) REFERENCES Standards(Standard_ID),
  FOREIGN KEY (Rule_ID) REFERENCES Rules(Rule_ID)
);
CREATE TABLE Remediations (
  Rule_ID INT PRIMARY KEY,
  Corrections TEXT NOT NULL,
  FOREIGN KEY (Rule_ID) REFERENCES Rules(Rule_ID)
);
CREATE TABLE Save (
  Save_ID INT AUTO_INCREMENT PRIMARY KEY,
  Standard_ID INT NOT NULL,
  Answer TEXT NOT NULL,
  Results INT NOT NULL,
  Complete TINYINT NOT NULL,
  Password TEXT NOT NULL,
  FOREIGN KEY (Standard_ID) REFERENCES Standards(Standard_ID)
);
