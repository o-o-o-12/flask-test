document.addEventListener('DOMContentLoaded', () => {
  const categorySelect = document.getElementById('category_select');
  const targetButton = document.getElementById('start-btn'); 

  if (!categorySelect || !targetButton) {
    return;
  }

  const syncSubmitButton = () => {
    const hasSelection = categorySelect.value.trim() !== '';
    targetButton.disabled = !hasSelection;
  };

  syncSubmitButton();
  window.addEventListener('pageshow', syncSubmitButton);
  categorySelect.addEventListener('change', syncSubmitButton);
});

document.addEventListener('DOMContentLoaded', () => {
  const categorySelect = document.getElementById('category_select2');
  // Target only the specific button by its ID
  const targetButton = document.getElementById('resume-btn'); 

  if (!categorySelect || !targetButton) {
    return;
  }

  const syncSubmitButton = () => {
    const hasSelection = categorySelect.value.trim() !== '';
    targetButton.disabled = !hasSelection;
  };

  syncSubmitButton();
  window.addEventListener('pageshow', syncSubmitButton);
  categorySelect.addEventListener('change', syncSubmitButton);
});



document.addEventListener('DOMContentLoaded', () => {
  const skipBtn = document.getElementById('skip');
  const replacementBtn = document.getElementById('btn-replacement');
  const initialBtn = document.getElementById('btn-initial'); 

  if (skipBtn) {
    skipBtn.addEventListener('click', async () => {
      // 1. Swap the UI buttons immediately
      skipBtn.hidden = true;

      if (initialBtn) {
        initialBtn.hidden = true;
      }

      if (replacementBtn) {
        replacementBtn.hidden = false;
      }

    });
  }
});

document.addEventListener('DOMContentLoaded', function() {

    const updateBtns = document.querySelectorAll('.but');


    updateBtns.forEach(function(btn) {
        btn.addEventListener('click', function() {
            const routeUrl = this.dataset.url;

            fetch(routeUrl)
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Network response was not ok');
                    }
                    return response.text();
                })
                .then(data => {
                    const textElement = document.querySelector('.target-text');
                    if (textElement) {
                        textElement.textContent = data;
                    }
                })
                .catch(error => {
                    console.error('Error fetching text:', error);
                });
        });
    });
});


document.addEventListener('DOMContentLoaded', () => {
  const skipBtn = document.getElementById('skip2');
  const replacementBtn = document.getElementById('btn-replacement2');
  const initialBtn = document.getElementById('btn-initial2'); 

  if (skipBtn) {
    skipBtn.addEventListener('click', async () => {

      skipBtn.hidden = true;

      if (initialBtn) {
        initialBtn.hidden = true;
      }

      if (replacementBtn) {
        replacementBtn.hidden = false;
      }

    });
  }
});

document.addEventListener('DOMContentLoaded', function() {
    const updateBtns = document.querySelectorAll('.but2');

    updateBtns.forEach(function(btn) {
        btn.addEventListener('click', function() {
            const routeUrl = this.dataset.url;

            fetch(routeUrl)
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Network response was not ok');
                    }
                    return response.text();
                })
                .then(data => {
                    const textElement = document.querySelector('.target-text2');
                    if (textElement) {
                        textElement.textContent = data;
                    }
                })
                .catch(error => {
                    console.error('Error fetching text:', error);
                });
        });
    });
});

document.addEventListener('DOMContentLoaded', () => {
  const skipBtn = document.getElementById('skip3');
  const replacementBtn = document.getElementById('btn-replacement3');
  const initialBtn = document.getElementById('btn-initial3');

  if (skipBtn) {
    skipBtn.addEventListener('click', async () => {
      skipBtn.hidden = true;

      if (initialBtn) {
        initialBtn.hidden = true;
      }

      if (replacementBtn) {
        replacementBtn.hidden = false;
      }
    });
  }
});

document.addEventListener('DOMContentLoaded', function() {
    const updateBtns = document.querySelectorAll('.but3');
    updateBtns.forEach(function(btn) {
        btn.addEventListener('click', function() {
            const routeUrl = this.dataset.url;

            fetch(routeUrl)
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Network response was not ok');
                    }
                    return response.text();
                })
                .then(data => {
                    const textElement = document.querySelector('.target-text3');
                    if (textElement) {
                        textElement.textContent = data;
                    }
                })
                .catch(error => {
                    console.error('Error fetching text:', error);
                });
        });
    });
});




document.addEventListener("DOMContentLoaded", () => {
    const prevBtn = document.getElementById("prev-btn");
    const nextBtn = document.getElementById("next-btn");
    const descEl = document.getElementById("item-desc");
    const reasonEl = document.getElementById("item-reason");

    let currentIndex = 0;

    function loadItem(newIndex) {
        if (newIndex < 0) return;

        fetch(`/get-item/${newIndex}`)
            .then(response => response.json())
            .then(data => {
                descEl.textContent = data.Description;
                reasonEl.textContent = data.Reason;

                currentIndex = data.index;
                prevBtn.classList.toggle("hidden", data.firstItem);
                nextBtn.disabled = data.lastItem;
            })
            .catch(error => console.error("Error fetching item:", error));
    }

    nextBtn.addEventListener("click", () => {
        loadItem(currentIndex + 1);
    });

    prevBtn.addEventListener("click", () => {
        loadItem(currentIndex - 1);
    });
});

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('label').forEach((label) => {
    const radio = label.querySelector('input[type="radio"]');
    if (!radio) return;

    let wasChecked = false;
    label.addEventListener('pointerdown', () => {
      wasChecked = radio.checked;
    });

    radio.addEventListener('click', () => {
      if (wasChecked) {
        radio.checked = false;
        wasChecked = false;
      }
    });
  });
});



