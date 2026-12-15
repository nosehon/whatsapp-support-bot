require "test_helper"

class BusinessFaqTest < ActiveSupport::TestCase
  test "normalizes case accents and punctuation deterministically" do
    faq = BusinessFaq.create!(question: "¿Cuál es el HORARIO?", answer: "De 9 a 5")
    assert_equal "cual es el horario", faq.normalized_question
    assert_equal faq.id, BusinessFaq.find_by(normalized_question: BusinessFaq.normalize("Cual es el horario!")).id
  end

  test "facts only match configured exact aliases" do
    fact = BusinessFact.create!(key: "hours", value: "09:00–17:00", aliases: "¿Cuál es el horario?\nhorario")
    assert_equal fact, BusinessFact.lookup("Cual es el horario")
    assert_nil BusinessFact.lookup("¿Abren mañana?")
  end
end
